#!/usr/bin/env python3
"""Resumable, budget-limited API helpers for local knowledge preparation."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import fcntl
import json
import math
import mimetypes
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

PROCESSING_VERSION = "mono16k-mp3-48k-segment600-v1"
SEGMENT_SECONDS = 600
TRANSCRIPTION_USD_PER_MINUTE = {"gpt-transcribe": 0.0045, "gpt-4o-transcribe": 0.006, "gpt-4o-mini-transcribe": 0.003}
MEDIA_EXTENSIONS = {".ogg", ".mp4", ".mp3", ".wav", ".m4a", ".flac", ".webm", ".mov"}


class APIError(RuntimeError):
    """Sanitized API error; raw responses and credentials are never exposed."""

    def __init__(self, status=None, code="request_failed", retryable=False):
        self.status, self.code, self.retryable = status, code, retryable
        super().__init__(f"API request failed (HTTP {status or 'unavailable'}, code={code}).")


class BudgetExceeded(RuntimeError):
    pass


def read_env(path=Path(".env")) -> dict:
    """Read simple dotenv assignments without interpolation or shell execution."""
    values = {}
    path = Path(path)
    if path.exists():
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line.startswith("export "):
                line = line[7:].lstrip()
            key, separator, value = line.partition("=")
            if not separator or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key.strip()):
                continue
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            else:
                value = re.split(r"\s+#", value, maxsplit=1)[0].rstrip()
            values[key.strip()] = value
    values.update(os.environ)
    return values


def atomic_write(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("Generated output must be a regular file.")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".knowledge-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


class CostLedger:
    """Reserve every attempt before sending; failed attempts remain conservative estimates."""

    def __init__(self, path: Path, max_cost=10.0):
        self.path = Path(path)
        self.max_cost = float(max_cost)
        if not math.isfinite(self.max_cost) or self.max_cost <= 0:
            raise ValueError("Maximum cost must be a finite positive number.")
        if self.path.is_symlink() or (self.path.exists() and self.path.stat().st_nlink > 1):
            raise ValueError("Ledger must not be a symlink or hard link.")
        self.lock = threading.Lock()
        self.events = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    self.events.append(json.loads(line))
        self.reserved = sum(float(e.get("estimated_cost_usd", 0)) for e in self.events if e.get("event") == "attempt_reserved")
        if not math.isfinite(self.reserved) or self.reserved < 0:
            raise ValueError("Invalid persisted cost ledger.")

    def append(self, event):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        record = {"time": datetime.now(timezone.utc).isoformat(), **event}
        # Only internally constructed metadata is accepted, never API payloads.
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.events.append(record)

    def reserve(self, endpoint, model, estimated_cost=0.0, seconds=None):
        cost = float(estimated_cost)
        if not math.isfinite(cost) or cost < 0:
            raise ValueError("Estimated request cost must be finite and nonnegative.")
        with self.lock:
            if self.reserved + cost > self.max_cost + 1e-12:
                raise BudgetExceeded("Estimated API attempt would exceed the configured cumulative budget.")
            request_id = uuid.uuid4().hex
            self.append({"event": "attempt_reserved", "request_id": request_id, "endpoint": endpoint, "model": model, "seconds": seconds, "estimated_cost_usd": cost, "actual_cost_usd": None})
            self.reserved += cost
            return request_id

    def finish(self, request_id, status, usage=None):
        # Provider usage is numeric-only; invoices determine actual billed cost.
        safe_usage = {}
        if isinstance(usage, dict):
            safe_usage = {k: v for k, v in usage.items() if re.fullmatch(r"[a-z_]{1,64}", str(k)) and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)}
        with self.lock:
            self.append({"event": "attempt_finished", "request_id": request_id, "status": status, "usage": safe_usage, "actual_cost_usd": None})


class OpenAIClient:
    def __init__(self, api_key=None, base_url=None, env_file=Path(".env"), ledger=None, max_attempts=3, timeout=300, opener=None, sleep=None):
        env = read_env(env_file)
        self.api_key = api_key if api_key is not None else env.get("OPENAI_API_KEY", "")
        self.base_url = (base_url or env.get("OPENAI_API_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        parsed = urllib.parse.urlsplit(self.base_url)
        if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("API base URL must be an HTTP(S) URL without credentials or query parameters.")
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is not configured.")
        self.ledger = ledger
        self.max_attempts = min(3, max(1, int(max_attempts)))
        self.timeout = timeout
        self.opener = opener or urllib.request.urlopen
        self.sleep = sleep or time.sleep
        self._fatal_error = None
        self._fatal_lock = threading.Lock()

    def __repr__(self):
        return "<OpenAIClient credentials=redacted>"

    def _request(self, endpoint, body, content_type, model, estimated_cost=0.0, seconds=None):
        if not re.fullmatch(r"/?[a-z][a-z0-9_/-]*", endpoint) or ".." in endpoint:
            raise ValueError("Invalid API endpoint.")
        for attempt in range(self.max_attempts):
            with self._fatal_lock:
                if self._fatal_error is not None:
                    raise APIError(*self._fatal_error) from None
            request_id = self.ledger.reserve(endpoint, model, estimated_cost, seconds) if self.ledger else None
            request = urllib.request.Request(self.base_url + "/" + endpoint.lstrip("/"), data=body, headers={"Authorization": "Bearer " + self.api_key, "Content-Type": content_type}, method="POST")
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    raw = response.read()
                try:
                    result = json.loads(raw)
                except (ValueError, UnicodeError):
                    raise APIError(code="invalid_json") from None
                if not isinstance(result, dict):
                    raise APIError(code="invalid_response")
                if request_id:
                    self.ledger.finish(request_id, "success", result.get("usage"))
                return result
            except urllib.error.HTTPError as error:
                code = "http_error"
                try:
                    parsed = json.loads(error.read())
                    supplied = parsed.get("error", {}).get("code") or parsed.get("error", {}).get("type")
                    if isinstance(supplied, str) and re.fullmatch(r"[a-zA-Z0-9_]{1,64}", supplied):
                        code = supplied
                except (ValueError, AttributeError, UnicodeError):
                    pass
                if self.api_key and self.api_key in code:
                    code = "redacted_error"
                retryable = error.code == 429 or 500 <= error.code <= 599
                if code in {"insufficient_quota", "billing_hard_limit_reached", "invalid_api_key", "model_not_found", "model_not_available"}:
                    retryable = False
                failure = APIError(error.code, code, retryable)
                if error.code in {401, 403, 404} or code in {"insufficient_quota", "billing_hard_limit_reached", "invalid_api_key", "model_not_found", "model_not_available"}:
                    with self._fatal_lock:
                        self._fatal_error = (error.code, code)
            except (urllib.error.URLError, TimeoutError, OSError):
                failure = APIError(code="connection_error", retryable=True)
            except APIError as error:
                failure = error
            if request_id:
                self.ledger.finish(request_id, f"failed:{failure.status or failure.code}")
            if not failure.retryable or attempt + 1 == self.max_attempts:
                raise failure from None
            self.sleep(min(4, 2 ** attempt))
        raise APIError(code="retry_exhausted")

    def json_request(self, endpoint, payload):
        model = payload.get("model", "unknown") if isinstance(payload, dict) else "unknown"
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        estimated_cost = 0.0
        if endpoint.strip("/") == "embeddings" and model == "text-embedding-3-small":
            inputs = payload.get("input", [])
            if isinstance(inputs, str):
                inputs = [inputs]
            # UTF-8 bytes form a conservative token upper bound, not a tokenizer.
            estimated_cost = sum(len(t.encode("utf-8")) for t in inputs if isinstance(t, str)) / 1_000_000 * 0.02
        return self._request(endpoint, body, "application/json", model, estimated_cost)

    def transcribe(self, file, model="gpt-transcribe", seconds=None):
        path = Path(file)
        if not path.is_file() or path.is_symlink():
            raise ValueError("Transcription input must be a regular media file.")
        if model not in TRANSCRIPTION_USD_PER_MINUTE:
            raise ValueError("No cost estimate is configured for the requested transcription model.")
        duration = probe_duration(path) if seconds is None else float(seconds)
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("Audio duration must be positive and finite.")
        boundary = "knowledge-" + uuid.uuid4().hex
        suffix = path.suffix.lower() if re.fullmatch(r"\.[a-z0-9]{1,6}", path.suffix.lower()) else ".bin"
        # Generic upload filename keeps private source names local.
        content_type = mimetypes.guess_type("audio" + suffix)[0] or "application/octet-stream"
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{model}\r\n" + f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"audio{suffix}\"\r\nContent-Type: {content_type}\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        result = self._request("audio/transcriptions", body, "multipart/form-data; boundary=" + boundary, model, duration / 60 * TRANSCRIPTION_USD_PER_MINUTE[model], duration)
        if not isinstance(result.get("text"), str):
            raise APIError(code="missing_transcript_text")
        return result

    def embed_texts(self, texts, model="text-embedding-3-small", dimensions=1536):
        texts = list(texts)
        if not isinstance(dimensions, int) or isinstance(dimensions, bool) or dimensions <= 0:
            raise ValueError("Embedding dimensions must be a positive integer.")
        if any(not isinstance(t, str) or not t.strip() for t in texts):
            raise ValueError("Embedding inputs must be nonempty strings.")
        vectors = []
        for start in range(0, len(texts), 64):
            batch = texts[start:start + 64]
            result = self.json_request("embeddings", {"model": model, "input": batch, "dimensions": dimensions})
            rows = result.get("data")
            if not isinstance(rows, list) or len(rows) != len(batch):
                raise APIError(code="invalid_embedding_count")
            ordered = [None] * len(batch)
            for row in rows:
                if not isinstance(row, dict):
                    raise APIError(code="invalid_embedding_row")
                index, vector = row.get("index"), row.get("embedding")
                if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < len(batch) or ordered[index] is not None:
                    raise APIError(code="invalid_embedding_index")
                if not isinstance(vector, list) or len(vector) != dimensions or any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) for v in vector):
                    raise APIError(code="invalid_embedding_vector")
                ordered[index] = vector
            vectors.extend(ordered)
        return vectors


def embed_texts(texts, model="text-embedding-3-small", dimensions=1536, client=None):
    return (client or OpenAIClient()).embed_texts(texts, model=model, dimensions=dimensions)


def probe_duration(path: Path) -> float:
    try:
        result = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)], check=True, capture_output=True, timeout=60)
        seconds = float(json.loads(result.stdout)["format"]["duration"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError):
        raise ValueError("Unable to inspect media duration with ffprobe.") from None
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Media duration must be positive and finite.")
    return seconds


def safe_source(source: Path, record: dict) -> Path:
    name = record.get("path", "")
    relative = PurePosixPath(name)
    if not name or relative.is_absolute() or any(p in {"", ".", ".."} for p in name.split("/")) or "\\" in name:
        raise ValueError("Unsafe source path in catalog.")
    path = source.joinpath(*relative.parts)
    if source not in path.resolve().parents:
        raise ValueError("Catalog source resolves outside the archive.")
    for ancestor in (path, *path.parents):
        if ancestor == source:
            break
        if ancestor.is_symlink():
            raise ValueError("Catalog source contains a symlink.")
    if not path.is_file():
        raise ValueError("Catalog source is missing.")
    if not re.fullmatch(r"[0-9a-f]{64}", str(record.get("sha256", ""))):
        raise ValueError("Invalid source hash in catalog.")
    checksum = hashlib.sha256(path.read_bytes()).hexdigest()
    if checksum != record["sha256"]:
        raise ValueError("Source hash changed; regenerate the catalog.")
    return path


def validate_output(source: Path, output: Path, catalog: Path):
    if source.is_symlink():
        raise ValueError("Source directory must not be a symlink.")
    output = output.absolute()
    for ancestor in (output, *output.parents):
        if ancestor.is_symlink():
            raise ValueError("Output path must not contain symlinks.")
    source, output = source.resolve(), output.resolve()
    if not source.is_dir() or source == output or source in output.parents or output in source.parents:
        raise ValueError("Source and output directories must be separate and non-overlapping.")
    if output in catalog.resolve().parents or output == catalog.resolve():
        raise ValueError("Catalog must remain outside generated output.")
    # Existing output directories and files must not redirect writes elsewhere.
    if output.exists():
        if not output.is_dir() or any(p.is_symlink() for p in output.rglob("*")):
            raise ValueError("Output must be a directory without symlinks.")
    return source, output


def cache_key(sha256, model):
    return hashlib.sha256(f"{sha256}:{model}:{PROCESSING_VERSION}".encode()).hexdigest()


def convert_segment(source: Path, destination: Path, start: float, duration: float):
    try:
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(source), "-ss", str(start), "-t", str(duration), "-vn", "-ac", "1", "-ar", "16000", "-codec:a", "libmp3lame", "-b:a", "48k", "-y", str(destination)], check=True, capture_output=True, timeout=max(60, duration * 3))
    except (OSError, subprocess.SubprocessError):
        raise ValueError("Media conversion with ffmpeg failed.") from None


def transcribe_record(source, output, record, model, client, probe=probe_duration, convert=convert_segment):
    path = safe_source(source, record)
    key = cache_key(record["sha256"], model)
    directory = output / "cache" / key
    directory.mkdir(parents=True, exist_ok=True)
    duration = probe(path)
    segments = []
    for ordinal, start in enumerate(range(0, math.ceil(duration), SEGMENT_SECONDS)):
        end = min(duration, start + SEGMENT_SECONDS)
        cache_path = directory / f"segment-{ordinal:05d}.json"
        segment = None
        if cache_path.exists():
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if cached.get("sha256") == record["sha256"] and cached.get("model") == model and cached.get("processing_version") == PROCESSING_VERSION and cached.get("start") == start and abs(cached.get("end", -1) - end) < 1e-6 and isinstance(cached.get("text"), str):
                segment = cached
        if segment is None:
            with tempfile.TemporaryDirectory(prefix="knowledge-audio-") as temporary:
                upload = Path(temporary) / "audio.mp3"
                convert(path, upload, start, end - start)
                response = client.transcribe(upload, model=model, seconds=end - start)
            segment = {"sha256": record["sha256"], "model": model, "processing_version": PROCESSING_VERSION, "start": start, "end": end, "text": response["text"]}
            atomic_write(cache_path, json.dumps(segment, ensure_ascii=False, allow_nan=False) + "\n")
        segments.append({"start": segment["start"], "end": segment["end"], "text": segment["text"]})
    if hashlib.sha256(path.read_bytes()).hexdigest() != record["sha256"]:
        raise ValueError("Source changed during transcription.")
    return {"source_id": record.get("source_id"), "path": record["path"], "sha256": record["sha256"], "private": "private_source" in record.get("flags", []) or "grupuri private" in record["path"].casefold(), "seconds": duration, "text": "\n\n".join(s["text"] for s in segments), "segments": segments, "model": model, "processing_version": PROCESSING_VERSION, "cache_key": key, "approved_for_indexing": False}


def _run_transcriptions(source, catalog, output, workers=4, model="gpt-transcribe", limit=None, max_cost=10.0, env_file=Path(".env"), client=None):
    source, output = validate_output(Path(source), Path(output), Path(catalog))
    if not 1 <= workers <= 16 or (limit is not None and limit <= 0):
        raise ValueError("Workers must be 1–16 and limit must be positive.")
    if model not in TRANSCRIPTION_USD_PER_MINUTE:
        raise ValueError("Requested model has no configured cost estimate.")
    records = [json.loads(line) for line in Path(catalog).read_text(encoding="utf-8").splitlines() if line.strip()]
    records = [r for r in records if Path(r.get("path", "")).suffix.lower() in MEDIA_EXTENSIONS]
    if any(not isinstance(r.get("source_id"), str) or not r["source_id"] or not re.fullmatch(r"[0-9a-f]{64}", str(r.get("sha256", ""))) for r in records):
        raise ValueError("Catalog media records require nonempty source IDs and SHA256 hashes.")
    if len({r["source_id"] for r in records}) != len(records):
        raise ValueError("Catalog contains duplicate media source IDs.")
    records.sort(key=lambda r: r["path"])
    current_hashes = {r["source_id"]: r["sha256"] for r in records}
    if limit is not None:
        records = records[:limit]
    output.mkdir(parents=True, exist_ok=True)
    ledger = CostLedger(output / "cost-ledger.jsonl", max_cost=max_cost)
    client = client or OpenAIClient(env_file=env_file, ledger=ledger)
    if client.ledger is not ledger:
        client.ledger = ledger
    grouped = {}
    for record in records:
        grouped.setdefault(record["sha256"], []).append(record)
    successes, failures = [], []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(transcribe_record, source, output, group[0], model, client): group for group in grouped.values()}
        done = 0
        for future in as_completed(pending):
            group = pending[future]
            try:
                base = future.result()
                for record in group:
                    safe_source(source, record)
                    result = {**base, "source_id": record.get("source_id"), "path": record["path"], "private": "private_source" in record.get("flags", []) or "grupuri private" in record["path"].casefold()}
                    successes.append(result)
            except Exception as error:
                # Class and sanitized API/budget codes suffice; no raw server output.
                reason = str(error) if isinstance(error, (APIError, BudgetExceeded)) else type(error).__name__
                failures.extend({"source_id": r.get("source_id"), "path": r["path"], "error": reason} for r in group)
            done += 1
            print(f"Transcription progress: {done}/{len(grouped)} unique files; completed sources {len(successes)}; failed sources {len(failures)}.", flush=True)
    successes.sort(key=lambda r: r["path"])
    # Include prior successful outputs on a resumed or limited run, replacing by source ID.
    previous = output / "transcripts.jsonl"
    merged = {}
    failed_ids = {r["source_id"] for r in failures}
    if previous.exists():
        merged = {r["source_id"]: r for r in (json.loads(line) for line in previous.read_text(encoding="utf-8").splitlines() if line.strip()) if r.get("model") == model and r.get("processing_version") == PROCESSING_VERSION and current_hashes.get(r.get("source_id")) == r.get("sha256") and r.get("source_id") not in failed_ids}
    merged.update({r["source_id"]: r for r in successes})
    atomic_write(previous, "".join(json.dumps(r, ensure_ascii=False, allow_nan=False) + "\n" for r in sorted(merged.values(), key=lambda r: r["path"])))
    summary = {"model": model, "processing_version": PROCESSING_VERSION, "selected_sources": len(records), "unique_selected_hashes": len(grouped), "successful_selected_sources": len(successes), "failed_selected_sources": len(failures), "stored_transcripts": len(merged), "estimated_cumulative_api_cost_usd": ledger.reserved, "actual_cost_usd": None, "max_cost_usd": max_cost, "cost_note": "Conservative estimate counts every attempt, including retries and uncertain failed requests; actual billing is determined by the provider invoice.", "segment_time_note": "Start/end values are conversion window boundaries, not word-level alignment.", "failures": failures}
    atomic_write(output / "report.json", json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    atomic_write(output / "report.md", "# Transcrierea locală a materialelor\n\n" + f"Model: `{model}`. Surse selectate: {len(records)}. Reușite: {len(successes)}. Eșuate: {len(failures)}.\n\n" + f"Cost API cumulat estimat conservator: {ledger.reserved:.4f} USD; plafon configurat: {max_cost:.2f} USD. Costul facturat efectiv nu este cunoscut.\n\n" + "Încercările și reluările sunt în `cost-ledger.jsonl`. Segmentele reușite se reutilizează la reluare. Textele private rămân marcate și nu sunt aprobate pentru indexare. Limitele segmentelor sunt ferestre de conversie, nu aliniere la nivel de cuvânt. Erorile sunt în `report.json`.\n")
    return summary


def run_transcriptions(source, catalog, output, workers=4, model="gpt-transcribe", limit=None, max_cost=10.0, env_file=Path(".env"), client=None):
    source, output = validate_output(Path(source), Path(output), Path(catalog))
    output.mkdir(parents=True, exist_ok=True)
    lock_path = output / ".run.lock"
    if lock_path.is_symlink() or (lock_path.exists() and lock_path.stat().st_nlink > 1):
        raise ValueError("Run lock must be a regular unlinked file.")
    with lock_path.open("a") as handle:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("A transcription run is already writing this output directory.") from None
        return _run_transcriptions(source, catalog, output, workers, model, limit, max_cost, env_file, client)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("transcribe")
    command.add_argument("--source", type=Path, default=Path("data"))
    command.add_argument("--catalog", type=Path, default=Path("knowledge/work/catalog/manifest.jsonl"))
    command.add_argument("--output", type=Path, default=Path("knowledge/work/transcripts"))
    command.add_argument("--workers", type=int, default=4)
    command.add_argument("--model", default="gpt-transcribe")
    command.add_argument("--limit", type=int)
    command.add_argument("--max-cost", type=float, default=10.0)
    command.add_argument("--env-file", type=Path, default=Path(".env"))
    args = parser.parse_args()
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        parser.error("ffmpeg and ffprobe are required for media preparation.")
    try:
        result = run_transcriptions(args.source, args.catalog, args.output, args.workers, args.model, args.limit, args.max_cost, args.env_file)
    except (OSError, ValueError, BudgetExceeded, APIError) as error:
        message = str(error) if isinstance(error, (BudgetExceeded, APIError)) else type(error).__name__
        print("Transcription could not start: " + message, file=sys.stderr)
        return 1
    print(f"Finished: {result['successful_selected_sources']} completed; {result['failed_selected_sources']} failed; cumulative estimate USD {result['estimated_cumulative_api_cost_usd']:.4f}.")
    return 1 if result["failed_selected_sources"] else 0


if __name__ == "__main__":
    sys.exit(main())
