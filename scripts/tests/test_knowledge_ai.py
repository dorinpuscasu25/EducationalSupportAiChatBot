"""Mock-only tests; no API credentials or network calls are used."""

import contextlib
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import urllib.error

SPEC = importlib.util.spec_from_file_location("knowledge_ai", Path(__file__).parents[1] / "knowledge_ai.py")
ai = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ai)


class Response:
    def __init__(self, data):
        self.data = json.dumps(data).encode() if not isinstance(data, bytes) else data

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self):
        return self.data


def http_error(status, code="server_error", message="provider raw private content"):
    return urllib.error.HTTPError("https://example.test/v1", status, "failure", {}, io.BytesIO(json.dumps({"error": {"code": code, "message": message}}).encode()))


def record(path, name, source_id="source-1", private=False):
    return {"source_id": source_id, "path": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "flags": ["private_source"] if private else []}


class AITests(unittest.TestCase):
    def test_env_override_and_no_shell_interpolation(self):
        with tempfile.TemporaryDirectory() as temporary:
            env = Path(temporary) / "sample.env"
            env.write_text('OPENAI_API_KEY="from-file"\nEXAMPLE=$(echo unsafe)\nexport ITEM=value # comment\n')
            with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "from-process"}):
                parsed = ai.read_env(env)
                self.assertEqual(parsed["OPENAI_API_KEY"], "from-process")
                self.assertEqual(parsed["EXAMPLE"], "$(echo unsafe)")
                self.assertEqual(parsed["ITEM"], "value")
                self.assertNotIn("from-process", repr(ai.OpenAIClient(env_file=env)))

    def test_retry_accounting_is_resumable_and_budget_blocks_before_call(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            media = root / "private-original.mp3"
            media.write_bytes(b"audio-bytes")
            opener = mock.Mock(side_effect=[http_error(500), Response({"text": "Transcript"})])
            ledger = ai.CostLedger(root / "ledger.jsonl", max_cost=0.01)
            client = ai.OpenAIClient(api_key="secret-key", ledger=ledger, opener=opener, sleep=lambda _: None)
            result = client.transcribe(media, seconds=60)
            self.assertEqual(result["text"], "Transcript")
            self.assertEqual(opener.call_count, 2)
            self.assertAlmostEqual(ledger.reserved, 0.009)
            persisted = ai.CostLedger(root / "ledger.jsonl", max_cost=0.01)
            client.ledger = persisted
            with self.assertRaises(ai.BudgetExceeded):
                client.transcribe(media, seconds=60)
            self.assertEqual(opener.call_count, 2)
            events = [json.loads(line) for line in ledger.path.read_text().splitlines()]
            self.assertEqual(sum(e["event"] == "attempt_reserved" for e in events), 2)
            self.assertNotIn("secret-key", ledger.path.read_text())
            self.assertNotIn("Transcript", ledger.path.read_text())

    def test_auth_quota_and_missing_model_are_not_retried_or_leaked(self):
        for status, code in [(401, "invalid_api_key"), (429, "insufficient_quota"), (404, "model_not_found")]:
            with self.subTest(status=status):
                opener = mock.Mock(side_effect=http_error(status, code, "api-secret and private data"))
                client = ai.OpenAIClient(api_key="api-secret", opener=opener, sleep=lambda _: None)
                capture = io.StringIO()
                with contextlib.redirect_stdout(capture), contextlib.redirect_stderr(capture), self.assertRaises(ai.APIError) as raised:
                    client.json_request("embeddings", {"model": "test", "input": ["private data"]})
                self.assertEqual(opener.call_count, 1)
                self.assertNotIn("api-secret", str(raised.exception) + capture.getvalue())
                self.assertNotIn("private data", str(raised.exception) + capture.getvalue())

    def test_unavailable_model_stops_later_requests_in_same_run(self):
        opener = mock.Mock(side_effect=http_error(404, "model_not_found"))
        client = ai.OpenAIClient(api_key="mock", opener=opener)
        for _ in range(3):
            with self.assertRaises(ai.APIError):
                client.json_request("audio/transcriptions", {"model": "gpt-transcribe"})
        self.assertEqual(opener.call_count, 1)

    def test_transcription_multipart_uses_generic_name_and_only_required_fields(self):
        with tempfile.TemporaryDirectory() as temporary:
            media = Path(temporary) / "private-person-name.mp3"
            media.write_bytes(b"abc-audio")
            seen = []
            def opener(request, timeout):
                seen.append(request)
                return Response({"text": "abc"})
            client = ai.OpenAIClient(api_key="mock-key", opener=opener)
            client.transcribe(media, seconds=10)
            request = seen[0]
            self.assertEqual(request.full_url, "https://api.openai.com/v1/audio/transcriptions")
            body = request.data
            self.assertIn(b'filename="audio.mp3"', body)
            self.assertIn(b'name="model"', body)
            self.assertIn(b'gpt-transcribe', body)
            self.assertNotIn(b"private-person-name", body)
            self.assertNotIn(b"response_format", body)
            self.assertNotIn(b'name="language"', body)
            self.assertTrue(body.endswith(b"--\r\n"))

    def test_embedding_order_and_malformed_vectors_are_rejected(self):
        good = {"data": [{"index": 1, "embedding": [3.0, 4.0]}, {"index": 0, "embedding": [1.0, 2.0]}]}
        client = ai.OpenAIClient(api_key="mock", opener=lambda *args, **kwargs: Response(good))
        self.assertEqual(client.embed_texts(["one", "two"], dimensions=2), [[1.0, 2.0], [3.0, 4.0]])
        bad_rows = [
            [{"index": 0, "embedding": [1, 2]}, {"index": 0, "embedding": [3, 4]}],
            [{"index": 0, "embedding": [1, 2]}, {"index": 2, "embedding": [3, 4]}],
            [{"index": 0, "embedding": [1, 2]}, {"index": 1, "embedding": [3]}],
            [{"index": 0, "embedding": [1, 2]}, {"index": 1, "embedding": [math.nan, 4]}],
            [{"index": 0, "embedding": [1, 2]}, {"index": 1, "embedding": [True, 4]}],
        ]
        for rows in bad_rows:
            with self.subTest(rows=rows):
                client = ai.OpenAIClient(api_key="mock", opener=lambda *args, **kwargs: Response({"data": rows}))
                with self.assertRaises(ai.APIError):
                    client.embed_texts(["one", "two"], dimensions=2)

    def test_segment_cache_resumes_and_reuses_duplicate_hash(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source, output = root / "data", root / "output"
            source.mkdir()
            output.mkdir()
            original, duplicate = source / "one.ogg", source / "two.ogg"
            original.write_bytes(b"same-media")
            duplicate.write_bytes(original.read_bytes())
            first = record(original, original.name)
            second = record(duplicate, duplicate.name, "source-2", private=True)
            class FakeClient:
                calls = 0
                def transcribe(self, path, model, seconds):
                    self.calls += 1
                    return {"text": "segment " + str(self.calls)}
            client = FakeClient()
            def convert(path, destination, start, duration):
                destination.write_bytes(b"converted")
            result = ai.transcribe_record(source, output, first, "gpt-transcribe", client, probe=lambda _: 620, convert=convert)
            self.assertEqual(client.calls, 2)
            self.assertEqual([(s["start"], s["end"]) for s in result["segments"]], [(0, 600), (600, 620)])
            again = ai.transcribe_record(source, output, second, "gpt-transcribe", client, probe=lambda _: 620, convert=convert)
            self.assertEqual(client.calls, 2)
            self.assertEqual(again["text"], result["text"])
            self.assertEqual(again["source_id"], "source-2")
            self.assertTrue(again["private"])

    def test_catalog_dedup_and_stdout_only_counts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source, output = root / "data", root / "output"
            source.mkdir()
            first, second = source / "one.ogg", source / "two.ogg"
            first.write_bytes(b"identical")
            second.write_bytes(b"identical")
            records = [record(first, first.name), record(second, second.name, "source-2", private=True)]
            catalog = root / "catalog.jsonl"
            catalog.write_text(''.join(json.dumps(r) + '\n' for r in records))
            class FakeClient:
                ledger = None
            def process(source, output, rec, model, client):
                return {"source_id": rec["source_id"], "path": rec["path"], "sha256": rec["sha256"], "private": False, "text": "private transcript text", "segments": [], "seconds": 10, "model": model, "processing_version": ai.PROCESSING_VERSION}
            capture = io.StringIO()
            with mock.patch.object(ai, "transcribe_record", side_effect=process) as mocked, contextlib.redirect_stdout(capture):
                report = ai.run_transcriptions(source, catalog, output, client=FakeClient())
            self.assertEqual(mocked.call_count, 1)
            self.assertEqual(report["successful_selected_sources"], 2)
            self.assertNotIn("private transcript text", capture.getvalue())
            saved = [json.loads(line) for line in (output / "transcripts.jsonl").read_text().splitlines()]
            self.assertEqual(len(saved), 2)
            self.assertEqual(sum(r["private"] for r in saved), 1)

    def test_source_paths_output_overlap_and_symlinks_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = root / "data"
            source.mkdir()
            media = source / "audio.ogg"
            media.write_bytes(b"media")
            rec = record(media, media.name)
            for name in ('../audio.ogg', '/tmp/audio.ogg', 'folder/./audio.ogg', 'folder\\audio.ogg'):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    ai.safe_source(source, {**rec, "path": name})
            (source / "link.ogg").symlink_to(media)
            with self.assertRaises(ValueError):
                ai.safe_source(source, {**rec, "path": 'link.ogg'})
            catalog = root / "catalog.jsonl"
            catalog.write_text('')
            for output in (source, source / 'output', root):
                with self.subTest(output=output), self.assertRaises(ValueError):
                    ai.validate_output(source, output, catalog)
            alias = root / "alias"
            alias.symlink_to(root / 'elsewhere', target_is_directory=True)
            with self.assertRaises(ValueError):
                ai.validate_output(source, alias, catalog)


if __name__ == '__main__':
    unittest.main()
