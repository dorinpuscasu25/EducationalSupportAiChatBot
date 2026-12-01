#!/usr/bin/env python3
"""Build a local, read-only inventory without extracting or indexing content."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unicodedata

SCHEMA_VERSION = 1
GENERATED_FILES = ("manifest.jsonl", "summary.json", "duplicates.json", "report.md")
STATUS_LABELS = {
    "review": "De verificat pentru prima bază",
    "pending": "Necesită pregătire suplimentară",
    "excluded": "Exclus din prima bază",
}
ROLE_LABELS = {
    "official_lesson": "Lecții identificate după nume",
    "presentation": "Prezentări",
    "aggregate": "Documente agregate (all in one)",
    "bibliography": "Bibliografie și ghiduri suplimentare",
    "template": "Modele și șabloane",
    "worksheet": "Teme și fișe de lucru",
    "spreadsheet": "Foi de calcul",
    "private_conversation": "Conversații private",
    "ai_example": "Exemple generate cu AI",
    "audio": "Audio",
    "video": "Video",
    "image": "Imagini",
    "internal_brief": "Documente interne de pregătire",
    "unknown": "Alte materiale de clasificat",
}


def normalized(value: str) -> str:
    """Normalize only for matching; preserve source paths exactly in outputs."""
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(ch)
    )


def display_title(path: Path) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", path.stem)).strip()


def infer_location(relative: Path) -> dict:
    parts = [normalized(part) for part in relative.parts]
    modules = {int(n) for part in parts for n in re.findall(r"\bm\s*(\d+)(?=\b|_)", part)}
    module_id = next(iter(modules)) if len(modules) == 1 else None
    lesson_ids = set()
    ambiguous_lesson = False
    for part in parts:
        for match in re.finditer(r"\blecti(?:a|e|ei)\s*[_ -]*(\d+)(?=\b|_)", part):
            lesson_ids.add(int(match.group(1)))
            # A folder such as LECTIA 3-6 or LECTIA 1 SI 2 is not one lesson.
            tail = part[match.end():]
            if re.match(r"[\s_]*(?:-|–|—|si|&|,)\s*\d+(?=\b|_)", tail):
                ambiguous_lesson = True
    lesson_id = next(iter(lesson_ids)) if len(lesson_ids) == 1 and not ambiguous_lesson else None
    module_title = None
    if module_id is not None:
        for original, part in zip(relative.parts[:-1], parts[:-1]):
            match = re.match(r"\s*m\s*" + str(module_id) + r"\b[\s_-]*(.*)", part)
            if match:
                # The original title includes accents and casing.
                original_match = re.match(r"\s*[mM]\s*\d+\b[\s_-]*(.*)", original)
                module_title = unicodedata.normalize("NFC", original_match.group(1)).strip() if original_match else None
                break
    return {
        "module_id": module_id,
        "module_title": module_title,
        "lesson_id": lesson_id,
        "location_ambiguous": len(modules) > 1 or len(lesson_ids) > 1 or ambiguous_lesson,
    }


def classify(relative: Path, empty: bool = False) -> dict:
    parts = [normalized(part).strip() for part in relative.parts]
    text = "/".join(parts)
    name = parts[-1]
    extension = relative.suffix.lower()
    private = any("grupuri private" in part for part in parts)
    ai_example = "ai bot" in parts and "gpt" in parts
    archived = any(part in {"vechi", "arhiva", "arhive", "old", "archive"} for part in parts[:-1])
    student_responses = any("raspunsuri" in part for part in parts)
    internal = "ai bot" in parts and extension == ".docx"
    if ai_example:
        role = "ai_example"
    elif extension in {".ogg", ".mp3", ".wav", ".m4a", ".aac", ".flac"}:
        role = "audio"
    elif extension in {".mp4", ".mov", ".mkv", ".webm"}:
        role = "video"
    elif extension in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff"}:
        role = "image"
    elif private:
        role = "private_conversation"
    elif internal:
        role = "internal_brief"
    elif "all in one" in name:
        role = "aggregate"
    elif extension in {".xlsx", ".xls", ".csv", ".tsv", ".ods"}:
        role = "spreadsheet"
    elif any("bibliografie" in p or "biografie" in p for p in parts[:-1]):
        role = "bibliography"
    elif extension in {".pdf", ".pptx", ".ppt", ".odp"} and (
        extension in {".pptx", ".ppt", ".odp"} or "pdf lectii" in text or "prezentare" in name
    ):
        role = "presentation"
    elif "prompt" in name or "model" in name or "structura regulament" in name:
        role = "template"
    elif any("teme" in p or "tema de casa" in p for p in parts[:-1]) or re.search(r"\b(?:fisa|tema|teme|fise)\b", name):
        role = "worksheet"
    elif re.search(r"\blecti(?:a|e|ei)\s*[_ -]*\d+(?=\b|_)", name) and extension in {".docx", ".txt", ".md"}:
        role = "official_lesson"
    else:
        role = "unknown"

    status = "review"
    stage = "course_review"
    reason = "Clasificare propusă după cale și nume; conținutul și autoritatea trebuie verificate."
    flags = []
    if private:
        flags.append("private_source")
    if ai_example:
        flags.append("ai_generated_example")
    if archived:
        flags.append("archived_folder")
    if student_responses:
        flags.append("student_responses")
    if empty:
        flags.append("empty_file")
    if private or ai_example or archived or internal or student_responses or empty:
        status, stage = "excluded", "out_of_initial_scope"
        reasons = []
        if private:
            reasons.append("sursă privată: necesită selecție, anonimizare și validare separată")
        if ai_example:
            reasons.append("răspunsuri AI: necesită validare editorială separată")
        if archived:
            reasons.append("folder vechi/arhivă: versiunea curentă trebuie stabilită")
        if internal:
            reasons.append("document intern de pregătire, nu material didactic confirmat")
        if student_responses:
            reasons.append("răspunsuri ale cursanților: nu se includ în baza comună brută")
        if empty:
            reasons.append("fișier fără conținut binar")
        reason = "; ".join(reasons) + "."
    elif role == "aggregate":
        stage = "deduplication_review"
        reason = "Comparați cu lecțiile individuale; păstrați numai conținutul distinct și legăturile la originale."
    elif role == "spreadsheet":
        status, stage = "pending", "spreadsheet_preparation"
        reason = "Necesită descrierea foilor, intrărilor și formulelor, plus verificarea datelor personale."
    elif role in {"audio", "video"}:
        status, stage = "pending", "transcription"
        reason = "Necesită transcriere, marcaje de timp și verificarea provenienței."
    elif role == "image":
        status, stage = "pending", "visual_preparation"
        reason = "Necesită citire vizuală/OCR și asociere cu lecția."
    elif role == "unknown":
        status, stage = "pending", "classification_review"
        reason = "Rolul nu poate fi stabilit sigur după nume; verificați conținutul înainte de selecție."
    return {
        "role": role,
        "proposed_status": status,
        "stage": stage,
        "reason": reason,
        "flags": flags,
        "approved": False,
    }


def validate_paths(source: Path, output: Path) -> tuple[Path, Path]:
    source, output = source.resolve(), output.resolve()
    if not source.is_dir():
        raise ValueError(f"Source directory does not exist: {source}")
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("Source and output must be separate directories; neither may contain the other.")
    if output.exists() and not output.is_dir():
        raise ValueError(f"Output is not a directory: {output}")
    # Do not overwrite an existing symlink that might target a source file.
    for name in GENERATED_FILES:
        target = output / name
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError(f"Generated output must be a regular file, not a symlink or directory: {target}")
    return source, output


def scan_files(source: Path) -> tuple[list[dict], list[dict]]:
    records, warnings = [], []
    for parent, directories, files in os.walk(source, followlinks=False):
        parent_path = Path(parent)
        directories[:] = sorted(d for d in directories if not d.startswith(".") and not (parent_path / d).is_symlink())
        for name in sorted(files):
            if name.startswith(".") or name.startswith("~$"):
                continue
            path = parent_path / name
            relative = path.relative_to(source)
            if path.is_symlink():
                warnings.append({"path": relative.as_posix(), "reason": "symlink_skipped"})
                continue
            try:
                stat = path.stat()
                digest = hashlib.sha256()
                with path.open("rb") as handle:
                    for block in iter(lambda: handle.read(1024 * 1024), b""):
                        digest.update(block)
                after = path.stat()
                if stat.st_size != after.st_size or stat.st_mtime_ns != after.st_mtime_ns:
                    warnings.append({"path": relative.as_posix(), "reason": "file_changed_during_scan"})
                    continue
            except OSError as exc:
                warnings.append({"path": relative.as_posix(), "reason": "read_error", "error": str(exc)})
                continue
            records.append({
                "schema_version": SCHEMA_VERSION,
                "source_id": hashlib.sha256(relative.as_posix().encode("utf-8")).hexdigest(),
                "path": relative.as_posix(),
                "display_title": display_title(relative),
                "extension": relative.suffix.lower(),
                "size_bytes": stat.st_size,
                "sha256": digest.hexdigest(),
                **infer_location(relative),
                **classify(relative, stat.st_size == 0),
            })
    return sorted(records, key=lambda item: item["path"]), warnings


def build_catalog(source: Path, output: Path) -> dict:
    source, output = validate_paths(source, output)
    records, warnings = scan_files(source)
    grouped = defaultdict(list)
    for record in records:
        grouped[record["sha256"]].append(record["path"])
    duplicates = [{"sha256": digest, "paths": paths} for digest, paths in sorted(grouped.items()) if len(paths) > 1]
    summary = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": str(source),
        "total_files": len(records),
        "total_bytes": sum(record["size_bytes"] for record in records),
        "empty_files": sum(record["size_bytes"] == 0 for record in records),
        "approved_files": 0,
        "by_extension": dict(sorted(Counter(r["extension"] for r in records).items())),
        "by_role": dict(sorted(Counter(r["role"] for r in records).items())),
        "by_proposed_status": dict(sorted(Counter(r["proposed_status"] for r in records).items())),
        "by_stage": dict(sorted(Counter(r["stage"] for r in records).items())),
        "by_top_folder": dict(sorted(Counter(Path(r["path"]).parts[0] if len(Path(r["path"]).parts) > 1 else "(root)" for r in records).items())),
        "duplicate_groups": len(duplicates),
        "duplicate_extra_copies": sum(len(group["paths"]) - 1 for group in duplicates),
        "warnings": warnings,
        "limitations": [
            "Classification uses file paths and names only; no text, OCR, transcription, embeddings or database access.",
            "A non-empty container such as DOCX can still have no readable content; only zero-byte files are marked empty here.",
            "Only identical binary files are grouped as duplicates; text overlap and version differences require a separate review.",
            "Nothing is approved, copied into documents/, or indexed by this command.",
        ],
    }
    report = [
        "# Catalog local al materialelor", "",
        "Acesta este un inventar de pregătire. Nu indexează, nu extrage text, nu transcrie și nu apelează servicii externe.", "",
        f"Fișiere inventariate: **{summary['total_files']}**. Volum: **{summary['total_bytes'] / 1_000_000_000:.3f} GB**.",
        f"Fișiere aprobate pentru indexare: **0**. Fișiere cu zero octeți: **{summary['empty_files']}**.", "",
        "## Selecție propusă", "", "| Stare | Fișiere |", "|---|---:|",
    ]
    report.extend(f"| {STATUS_LABELS[status]} | {count} |" for status, count in summary["by_proposed_status"].items())
    report.extend(["", "## Tipuri de materiale", "", "| Tip propus | Fișiere |", "|---|---:|"])
    report.extend(f"| {ROLE_LABELS[role]} | {count} |" for role, count in summary["by_role"].items())
    report.extend([
        "", "## Duplicate binare", "",
        f"Sunt **{summary['duplicate_groups']}** grupuri, cu **{summary['duplicate_extra_copies']}** copii suplimentare identice binar.",
        "Lista din `duplicates.json` nu decide ce copie se păstrează și nu elimină nimic.", "",
        "## Cum folosim catalogul", "",
        "1. Verificăm clasificarea și proveniența materialelor propuse pentru prima bază.",
        "2. Comparăm documentele agregate cu lecțiile individuale și stabilim conținutul distinct.",
        "3. Pregătim separat foile de calcul, imaginile și materialele de transcris.",
        "4. Conversațiile private, răspunsurile AI, datele completate de cursanți și arhivele rămân în afara primei baze comune.",
        "5. Aprobarea se face într-o etapă separată. Rularea repetată a catalogului nu constituie aprobare.", "",
        "## Limite", "",
        "Clasificarea este dedusă din numele și calea fișierelor. Nu confirmă că un document este oficial sau actual.",
        "Un DOCX cu zero text poate avea dimensiune nenulă; această comandă detectează doar fișierele cu zero octeți.",
        "Suprapunerile de text și versiunile diferite nu sunt detectate de comparația hash-urilor.",
        "Fișierele ascunse, directoarele ascunse, fișierele temporare Office și legăturile simbolice nu sunt citite.",
        f"Avertismente la citire: **{len(warnings)}**; detalii în `summary.json`.", "",
    ])
    output.mkdir(parents=True, exist_ok=True)
    (output / "manifest.jsonl").write_text("".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records), encoding="utf-8")
    for name, content in (("summary.json", summary), ("duplicates.json", duplicates)):
        (output / name).write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "report.md").write_text("\n".join(report), encoding="utf-8")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("data"), help="Read-only source directory (default: data)")
    parser.add_argument("--output", type=Path, default=Path("knowledge/work/catalog"), help="Separate catalog directory (default: knowledge/work/catalog)")
    args = parser.parse_args()
    try:
        summary = build_catalog(args.source, args.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Cataloged {summary['total_files']} files; approved 0; duplicate groups {summary['duplicate_groups']}; warnings {len(summary['warnings'])}.")
    print(f"Report: {args.output.resolve() / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
