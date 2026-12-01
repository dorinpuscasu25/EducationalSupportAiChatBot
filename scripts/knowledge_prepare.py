#!/usr/bin/env python3
"""Extract selected DOCX sources and compare them locally without indexing."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import difflib
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

SCHEMA_VERSION = 1
EXTRACTOR_VERSION = "docx-ooxml-v1"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
MAX_XML_BYTES = 100 * 1024 * 1024
GENERATED_NAMES = ("selection.json", "documents.json", "comparison.json", "report.md", "extracted")


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def matching_text(text: str) -> str:
    """Fold Romanian accents and Unicode variants for matching, never output."""
    return " ".join(re.findall(r"\w+", "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(c)
    ), flags=re.UNICODE))


def tokens(text: str) -> list[str]:
    return matching_text(text).split()


def check_output(source: Path, output: Path, selection: Path) -> tuple[Path, Path]:
    if source.is_symlink():
        raise ValueError("The source directory must not be a symlink.")
    source, output = source.resolve(), output.absolute()
    if not source.is_dir():
        raise ValueError(f"Source directory does not exist: {source}")
    # Reject symlinks before resolving, including any existing ancestor.
    for parent in (output, *output.parents):
        if parent.is_symlink():
            raise ValueError(f"Output path contains a symlink: {parent}")
    output = output.resolve()
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("Source and output must be separate directories; neither may contain the other.")
    if output.exists() and not output.is_dir():
        raise ValueError("Output must be a directory.")
    if output == selection.resolve() or output in selection.resolve().parents:
        raise ValueError("The selection file must be outside the output directory.")
    for name in GENERATED_NAMES:
        path = output / name
        if path.is_symlink():
            raise ValueError(f"Generated output must not be a symlink: {path}")
        if path.exists():
            if name == "extracted":
                if not path.is_dir():
                    raise ValueError(f"Expected a directory: {path}")
                if any(p.is_symlink() for p in path.rglob("*")):
                    raise ValueError("The extracted output directory contains a symlink.")
            elif not path.is_file():
                raise ValueError(f"Expected a regular output file: {path}")
    return source, output


def checked_source(source: Path, entry: dict) -> tuple[Path, bytes]:
    name = entry.get("path", "")
    path = PurePosixPath(name)
    if not name or path.is_absolute() or any(p in {"..", "."} for p in name.split("/")) or "\\" in name:
        raise ValueError(f"Unsafe source path: {name!r}")
    if not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("source_id", ""))):
        raise ValueError(f"Invalid source_id for {name}")
    if not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256", ""))):
        raise ValueError(f"Invalid SHA256 for {name}")
    full = source.joinpath(*path.parts)
    for ancestor in (full, *full.parents):
        if ancestor == source:
            break
        if ancestor.is_symlink():
            raise ValueError(f"Source path contains a symlink: {name}")
    if source not in full.resolve().parents or not full.is_file():
        raise ValueError(f"Source is missing or outside source directory: {name}")
    if full.suffix.lower() != ".docx":
        raise ValueError(f"Only DOCX selection entries are supported: {name}")
    data = full.read_bytes()
    if digest(data) != entry["sha256"]:
        raise ValueError(f"SHA256 mismatch; regenerate/review the selection: {name}")
    return full, data


def read_xml(package: zipfile.ZipFile, name: str, optional: bool = False):
    try:
        info = package.getinfo(name)
    except KeyError:
        if optional:
            return None
        raise ValueError(f"Missing required OOXML part: {name}")
    if info.file_size > MAX_XML_BYTES:
        raise ValueError(f"OOXML part exceeds the extraction limit: {name}")
    data = package.read(name)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError(f"OOXML entities are not supported: {name}")
    return ET.fromstring(data)


def parse_relationships(package: zipfile.ZipFile, part="word/_rels/document.xml.rels") -> dict:
    root = read_xml(package, part, optional=True)
    return {} if root is None else {
        element.get("Id"): {"target": element.get("Target"), "target_mode": element.get("TargetMode", "Internal"), "type": element.get("Type", "").rsplit("/", 1)[-1]}
        for element in root
    }


def numbering_definitions(package: zipfile.ZipFile) -> dict:
    root = read_xml(package, "word/numbering.xml", optional=True)
    if root is None:
        return {}
    abstracts = {}
    for abstract in root.findall(W + "abstractNum"):
        levels = {}
        for level in abstract.findall(W + "lvl"):
            def val(name, fallback):
                child = level.find(W + name)
                return child.get(W + "val", fallback) if child is not None else fallback
            levels[int(level.get(W + "ilvl", 0))] = {"format": val("numFmt", "decimal"), "pattern": val("lvlText", "%1."), "start": int(val("start", "1"))}
        abstracts[abstract.get(W + "abstractNumId")] = levels
    result = {}
    for num in root.findall(W + "num"):
        abstract = num.find(W + "abstractNumId")
        if abstract is None:
            continue
        levels = {k: dict(v) for k, v in abstracts.get(abstract.get(W + "val"), {}).items()}
        for override in num.findall(W + "lvlOverride"):
            level = int(override.get(W + "ilvl", 0))
            start = override.find(W + "startOverride")
            if start is not None:
                levels.setdefault(level, {"format": "decimal", "pattern": "%1."})["start"] = int(start.get(W + "val", 1))
        result[num.get(W + "numId")] = levels
    return result


def paragraph_styles(package: zipfile.ZipFile) -> dict:
    root = read_xml(package, "word/styles.xml", optional=True)
    return {} if root is None else {s.get(W + "styleId"): s for s in root.findall(W + "style")}


def text_in(element) -> str:
    """Keep displayed run text, explicit tabs and breaks; omit deleted text."""
    if element.tag in {W + "del", W + "moveFrom"}:
        return ""
    if element.tag in {W + "t", M + "t"}:
        return element.text or ""
    if element.tag in {W + "tab", W + "ptab"}:
        return "\t"
    if element.tag in {W + "br", W + "cr"}:
        return "\n"
    if element.tag == W + "noBreakHyphen":
        return "‑"
    if element.tag == W + "softHyphen":
        return "\u00ad"
    return "".join(text_in(child) for child in element)


def detected_heading(text: str, style: str | None, style_element=None) -> tuple[int | None, str | None]:
    if style:
        match = re.match(r"(?:heading|titlu)\s*(\d+)", matching_text(style))
        if match:
            return min(6, int(match.group(1))), "paragraph_style"
        if matching_text(style) in {"title", "subtitle"}:
            return 1 if matching_text(style) == "title" else 2, "paragraph_style"
    if style_element is not None:
        outline = style_element.find(".//" + W + "outlineLvl")
        if outline is not None:
            return min(6, int(outline.get(W + "val", "0")) + 1), "style_outline"
    plain = matching_text(text)
    if len(text) < 180 and re.match(r"^(?:lectia|lectie|modul|modulul)\s+\d+(?:\s|$)", plain):
        return 1, "textual_lesson_label"
    # Uppercase alone is not enough: avoid turning emphatic prose into headings.
    return None, None


class Extractor:
    def __init__(self, package, entry):
        self.entry = entry
        self.relationships = parse_relationships(package)
        self.numbering = numbering_definitions(package)
        self.styles = paragraph_styles(package)
        self.counters = defaultdict(dict)
        self.ordinal = 0
        self.warnings = []

    def new_block(self, kind, text, path, **extra):
        ordinal = self.ordinal
        self.ordinal += 1
        block_id = digest(f"{self.entry['source_id']}:{self.entry['sha256']}:{ordinal}:{kind}".encode())
        return {"block_id": block_id, "ordinal": ordinal, "type": kind, "text": text, "ooxml_path": path, "source_id": self.entry["source_id"], "source_sha256": self.entry["sha256"], **extra}

    def list_metadata(self, paragraph, style):
        num_pr = paragraph.find(W + "pPr/" + W + "numPr")
        if num_pr is None and style in self.styles:
            num_pr = self.styles[style].find(W + "pPr/" + W + "numPr")
        if num_pr is None:
            return None
        num_id = num_pr.find(W + "numId")
        level = num_pr.find(W + "ilvl")
        if num_id is None or num_id.get(W + "val") == "0":
            return None
        num_id, level = num_id.get(W + "val"), int(level.get(W + "val", "0")) if level is not None else 0
        definition = self.numbering.get(num_id, {}).get(level)
        if not definition:
            return {"num_id": num_id, "level": level, "format": "unknown", "marker": "•", "marker_verified": False}
        counters = self.counters[num_id]
        counters[level] = counters.get(level, definition.get("start", 1) - 1) + 1
        for deeper in [v for v in counters if v > level]:
            del counters[deeper]
        pattern = definition["pattern"]
        marker = pattern
        if definition["format"] in {"decimal", "decimalZero"}:
            for match in re.findall(r"%([1-9])", pattern):
                n = int(match) - 1
                marker = marker.replace("%" + match, str(counters.get(n, self.numbering[num_id].get(n, {}).get("start", 1))))
        elif definition["format"] == "bullet":
            marker = "•"
        else:
            marker = f"{counters[level]}."
        return {"num_id": num_id, "level": level, "format": definition["format"], "pattern": pattern, "marker": marker, "marker_verified": definition["format"] in {"decimal", "bullet"}}

    def paragraph(self, element, path):
        text = text_in(element).strip()
        style_tag = element.find(W + "pPr/" + W + "pStyle")
        style = style_tag.get(W + "val") if style_tag is not None else None
        level, heading_reason = detected_heading(text, style, self.styles.get(style))
        list_info = self.list_metadata(element, style)
        links = []
        for link in element.iter(W + "hyperlink"):
            relationship_id = link.get(R + "id")
            links.append({"text": text_in(link), "relationship_id": relationship_id, "anchor": link.get(W + "anchor"), **self.relationships.get(relationship_id, {})})
        images = []
        for image in element.iter():
            relationship_id = image.get(R + "embed") or image.get(R + "link")
            if image.tag == "{urn:schemas-microsoft-com:vml}imagedata":
                relationship_id = image.get(R + "id")
            if relationship_id:
                images.append({"relationship_id": relationship_id, **self.relationships.get(relationship_id, {})})
        descriptions = [dict(e.attrib) for e in element.iter(WP + "docPr")]
        if images or descriptions:
            self.warnings.append({"code": "visual_content_requires_review", "ooxml_path": path, "relationships": images, "descriptions": descriptions})
        boxes = sum(1 for _ in element.iter(W + "txbxContent"))
        if boxes:
            self.warnings.append({"code": "text_box_order_requires_review", "ooxml_path": path, "count": boxes})
        math_count = sum(1 for _ in element.iter(M + "oMath"))
        if math_count:
            self.warnings.append({"code": "formula_flattened_requires_review", "ooxml_path": path, "count": math_count})
        if list_info and not list_info["marker_verified"]:
            self.warnings.append({"code": "list_marker_approximation", "ooxml_path": path, "numbering": list_info})
        if not text and not images and not boxes:
            return None
        kind = "heading" if level else "list_item" if list_info else "paragraph"
        return self.new_block(kind, text, path, style=style, heading_level=level, heading_reason=heading_reason, numbering=list_info, links=links, images=images, image_descriptions=descriptions, text_box_count=boxes)

    def table(self, element, path):
        rows = []
        for row_index, row in enumerate(element.findall(W + "tr")):
            cells = []
            for cell_index, cell in enumerate(row.findall(W + "tc")):
                cell_path = f"{path}/tr[{row_index}]/tc[{cell_index}]"
                blocks = self.container(cell, cell_path)
                grid_span = cell.find(W + "tcPr/" + W + "gridSpan")
                vertical_merge = cell.find(W + "tcPr/" + W + "vMerge")
                cells.append({"column_index": cell_index, "grid_span": int(grid_span.get(W + "val", "1")) if grid_span is not None else 1, "vertical_merge": vertical_merge.get(W + "val", "continue") if vertical_merge is not None else None, "blocks": blocks, "text": "\n".join(b["text"] for b in blocks)})
            rows.append({"row_index": row_index, "cells": cells})
        return self.new_block("table", "\n".join(" | ".join(c["text"] for c in row["cells"]) for row in rows), path, rows=rows)

    def container(self, container, path):
        blocks = []
        for index, element in enumerate(container):
            element_path = f"{path}/{local_name(element.tag)}[{index}]"
            if element.tag == W + "p":
                block = self.paragraph(element, element_path)
                if block:
                    blocks.append(block)
            elif element.tag == W + "tbl":
                blocks.append(self.table(element, element_path))
            elif element.tag in {W + "sdt", W + "sdtContent", W + "customXml", W + "ins"}:
                children = element.find(W + "sdtContent") if element.tag == W + "sdt" else element
                if children is not None:
                    blocks.extend(self.container(children, element_path))
            elif element.tag not in {W + "sectPr", W + "tcPr", W + "trPr", W + "tblPr", W + "tblGrid"}:
                self.warnings.append({"code": "unsupported_body_element", "tag": element.tag, "ooxml_path": element_path, "visible_text": text_in(element)})
        return blocks


def extract_docx(path: Path, entry: dict | None = None) -> dict:
    """Extract logical DOCX blocks. Callers may provide stable corpus provenance.

    Returned ``text`` joins body blocks; ``blocks`` preserves paragraphs/tables,
    ``warnings`` flags unsupported or visual features, and ``media_parts`` lists
    package images. No visual/OCR approval is implied. With omitted provenance,
    IDs are stable for the same absolute input path and byte-identical source.
    """
    path = Path(path)
    if entry is None:
        entry = {"path": path.name, "source_id": digest(str(path.resolve()).encode()), "sha256": digest(path.read_bytes())}
    with zipfile.ZipFile(path) as package:
        root = read_xml(package, "word/document.xml")
        body = root.find(W + "body")
        if body is None:
            raise ValueError(f"Missing document body: {entry['path']}")
        extractor = Extractor(package, entry)
        blocks = extractor.container(body, "/body")
        ancillary = []
        for name in sorted(package.namelist()):
            if re.fullmatch(r"word/(?:header\d+|footer\d+|footnotes|endnotes|comments)\.xml", name):
                extra_root = read_xml(package, name)
                ancillary.append({"part": name, "text": "\n".join(text_in(p).strip() for p in extra_root.iter(W + "p") if text_in(p).strip())})
                extractor.warnings.append({"code": "ancillary_part_requires_review", "part": name})
        counts = Counter(local_name(e.tag) for e in root.iter())
        for name in ("altChunk", "object", "sym", "fldSimple", "instrText", "del", "moveFrom", "ins", "moveTo", "footnoteReference", "endnoteReference", "commentReference", "AlternateContent"):
            if counts[name]:
                extractor.warnings.append({"code": "special_element_requires_review", "element": name, "count": counts[name]})
        media = [name for name in sorted(package.namelist()) if name.startswith("word/media/") and not name.endswith("/")]
    text = "\n\n".join(block["text"] for block in blocks if block["text"])
    return {"schema_version": SCHEMA_VERSION, "extractor_version": EXTRACTOR_VERSION, "source": entry, "approved_for_indexing": False, "blocks": blocks, "text": text, "characters": len(text), "words_for_comparison": len(tokens(text)), "media_parts": media, "relationships": extractor.relationships, "ancillary_parts": ancillary, "warnings": extractor.warnings, "body_text_empty": not bool(text.strip())}


def markdown(document: dict) -> str:
    source = document["source"]
    title = unicodedata.normalize("NFC", Path(source["path"]).stem)
    lines = [f"# {title}", "", f"Sursă: `{source['path']}`", f"SHA256: `{source['sha256']}`", "", "Extracție locală pentru verificare. Nu este aprobat pentru indexare.", ""]
    for block in document["blocks"]:
        lines.append(f"<!-- block_id: {block['block_id']} -->")
        text = block["text"]
        if block["type"] == "heading":
            lines.append("#" * min(6, block["heading_level"] + 1) + " " + text)
        elif block["type"] == "list_item":
            lines.append("  " * block["numbering"]["level"] + block["numbering"]["marker"] + " " + text)
        elif block["type"] == "table":
            # Explicit rows preserve ragged/merged cell information in JSON.
            lines.append("Tabel (ordinea rândurilor și celulelor este păstrată în JSON):")
            for row in block["rows"]:
                lines.append(f"Rând {row['row_index'] + 1}: " + " | ".join(c["text"].replace("\n", " / ") for c in row["cells"]))
        else:
            lines.append(text)
        for link in block.get("links", []):
            if link.get("target"):
                lines.append(f"Legătură: {link['text']} → {link['target']}")
        if block.get("images"):
            lines.append("[Conținut vizual: necesită verificare în original]")
        lines.append("")
    if document["ancillary_parts"]:
        lines.extend(["## Părți suplimentare pentru verificare", ""])
        for part in document["ancillary_parts"]:
            lines.extend([f"### {part['part']}", part["text"], ""])
    return "\n".join(lines)


def paragraph_units(document: dict) -> list[dict]:
    return [{"block_id": block["block_id"], "ordinal": block["ordinal"], "type": block["type"], "text": block["text"], "normalized": matching_text(block["text"])} for block in document["blocks"] if block["text"].strip()]


def shingles(words: list[str], width=8):
    if len(words) < width:
        return {tuple(words)} if words else set()
    return {tuple(words[i:i + width]) for i in range(len(words) - width + 1)}


def source_passages(units, reference_normalized: str, reference_shingles: set) -> list[dict]:
    """Report all non-exact paragraphs; threshold only labels review priority."""
    differences = []
    for unit in units:
        value = unit["normalized"]
        if not value or (" " + value + " ") in (" " + reference_normalized + " "):
            continue
        grams = shingles(value.split())
        coverage = len(grams & reference_shingles) / len(grams) if grams else 0
        differences.append({k: v for k, v in unit.items() if k != "normalized"} | {"shingle_coverage_in_reference": round(coverage, 4), "review_priority": "distinct_candidate" if coverage < 0.8 else "variant_candidate"})
    return differences


def lesson_segments(document: dict) -> list[dict]:
    result, current = [], None
    for block in document["blocks"]:
        label = matching_text(block["text"])
        match = re.match(r"^(?:lectia|lectie)\s+(\d+)(?:\s|$)", label)
        if match and len(block["text"]) < 180:
            current = {"lesson_id": int(match.group(1)), "heading_block_id": block["block_id"], "block_ids": []}
            result.append(current)
        if current:
            current["block_ids"].append(block["block_id"])
    return result


def compare(documents: list[dict], aggregate: dict) -> dict:
    aggregate_words = tokens(aggregate["text"])
    aggregate_normalized = " ".join(aggregate_words)
    aggregate_shingles = shingles(aggregate_words)
    lessons_text = "\n".join(d["text"] for d in documents)
    lesson_words = tokens(lessons_text)
    lesson_shingles = shingles(lesson_words)
    lesson_normalized = " ".join(lesson_words)
    comparisons = []
    for document in documents:
        words = tokens(document["text"])
        grams = shingles(words)
        alignment = difflib.SequenceMatcher(None, words, aggregate_words, autojunk=False)
        matching_tokens = sum(match.size for match in alignment.get_matching_blocks())
        comparisons.append({
            "lesson_id": document["source"].get("lesson_id"), "source_id": document["source"]["source_id"], "aggregate_source_id": aggregate["source"]["source_id"],
            "normalized_tokens": len(words), "ordered_matching_tokens": matching_tokens,
            "ordered_token_coverage": round(matching_tokens / len(words), 4) if words else 0,
            "shingle_coverage": round(len(grams & aggregate_shingles) / len(grams), 4) if grams else 0,
            "non_exact_lesson_passages": source_passages(paragraph_units(document), aggregate_normalized, aggregate_shingles),
            "canonical_decision": "requires_review",
        })
    aggregate_differences = source_passages(paragraph_units(aggregate), lesson_normalized, lesson_shingles)
    return {
        "schema_version": SCHEMA_VERSION, "matching_policy": "Accent/case/whitespace folded matching only; all extracted source text is preserved. Paragraphs that differ after normalization remain review candidates. Punctuation-only and accent-only changes are ignored for matching. Shingle coverage is not semantic equivalence or approval.",
        "shingle_width": 8, "approved_for_indexing": False, "lessons": comparisons,
        "aggregate_lesson_segments": lesson_segments(aggregate),
        "aggregate_non_exact_passages": aggregate_differences,
        "aggregate_distinct_candidates": sum(p["review_priority"] == "distinct_candidate" for p in aggregate_differences),
        "aggregate_variant_candidates": sum(p["review_priority"] == "variant_candidate" for p in aggregate_differences),
    }


def report_markdown(documents, aggregate, comparison, selection_hash):
    lines = ["# Pregătirea locală a pilotului M1", "", "Extracția și comparația sunt pentru verificare. Nu au fost generate embeddings și nu s-a scris în baza de date. Niciun material nu este aprobat automat pentru indexare.", "", f"Hash selecție: `{selection_hash}`.", "", "## Lecțiile extrase", "", "| Lecție | Blocuri | Cuvinte pentru comparație | Acoperire ordonată în agregat | Avertismente |", "|---|---:|---:|---:|---:|"]
    by_id = {r["source_id"]: r for r in comparison["lessons"]}
    for document in documents:
        row = by_id[document["source"]["source_id"]]
        lines.append(f"| {document['source'].get('lesson_id')} | {len(document['blocks'])} | {document['words_for_comparison']} | {row['ordered_token_coverage']:.1%} | {len(document['warnings'])} |")
    lines.extend(["", "Acoperirea măsoară potrivirea textului normalizat și ordinea cuvintelor. Nu certifică echivalența semantică sau corectitudinea.", "", "## Documentul agregat", "", f"Agregatul are {len(aggregate['blocks'])} blocuri și {aggregate['words_for_comparison']} cuvinte pentru comparație.", f"Au fost identificate {len(comparison['aggregate_lesson_segments'])} etichete de lecție, {comparison['aggregate_distinct_candidates']} pasaje distincte candidate și {comparison['aggregate_variant_candidates']} variante candidate care nu se potrivesc integral cu lecțiile separate.", "Pasajele care necesită comparație sunt păstrate integral în `comparison.json`. Nu s-a șters conținut și nu s-a ales automat o versiune canonică.", "", "## Limite și verificări necesare", "", "- Structura logică nu reprezintă randarea vizuală a documentelor originale; nu sunt calculate pagini DOCX.", "- Titlurile deduse din text sunt marcate separat de titlurile definite prin stil.", "- Numerotarea complexă, graficele, imaginile, casetele text, formulele, câmpurile și modificările urmărite necesită verificare dacă sunt semnalate.", "- Textul din tabele se păstrează pe rânduri și celule în JSON; celulele îmbinate au metadate, fără reconstruirea layoutului.", "- Fișierele originale și hash-urile selecției au fost verificate înainte de extracție; după extracție hash-urile sunt verificate din nou.", "- Transcrierile, prezentările PDF și fișele care nu sunt în selecție nu sunt extrase de această comandă.", "", "## Avertismente pe surse", ""])
    for document in [*documents, aggregate]:
        source = document["source"]
        lines.append(f"### {source['path']}")
        if document["warnings"]:
            counts = Counter(w["code"] for w in document["warnings"])
            lines.extend(f"- `{code}`: {count}" for code, count in sorted(counts.items()))
        else:
            lines.append("Niciun element special semnalat de extractor; verificarea conținutului rămâne necesară.")
        lines.append("")
    return "\n".join(lines)


def write_generated(path: Path, content: str) -> None:
    """Replace generated files atomically, leaving any hard-linked input intact."""
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Generated output must be a regular file: {path}")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, prefix=".prepare-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        temporary.replace(path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def prepare(selection: Path, source: Path, output: Path) -> dict:
    source, output = check_output(source, output, selection)
    selection_bytes = selection.read_bytes()
    selected = json.loads(selection_bytes)
    if selected.get("schema_version") != 1 or not isinstance(selected.get("lessons"), list) or not selected["lessons"]:
        raise ValueError("Unsupported or empty selection schema.")
    entries = [dict(e, role="official_lesson") for e in selected["lessons"]]
    entries.append(dict(selected["aggregate_to_compare"], role="aggregate"))
    if len({e.get("source_id") for e in entries}) != len(entries) or len({e.get("path") for e in entries}) != len(entries):
        raise ValueError("Selection contains duplicate source IDs or paths.")
    # Validate all inputs before extracting or writing any generated output.
    checked = [checked_source(source, entry) for entry in entries]
    documents = [extract_docx(path, entry) for entry, (path, _) in zip(entries, checked)]
    if any(document["body_text_empty"] for document in documents):
        raise ValueError("At least one selected source has no body text; review it before preparation.")
    for entry, (path, original) in zip(entries, checked):
        if digest(path.read_bytes()) != entry["sha256"] or digest(original) != entry["sha256"]:
            raise ValueError(f"Source changed while extracting: {entry['path']}")
    aggregate, documents = documents[-1], documents[:-1]
    comparison = compare(documents, aggregate)
    selection_hash = digest(selection_bytes)
    output.mkdir(parents=True, exist_ok=True)
    extracted = output / "extracted"
    extracted.mkdir(exist_ok=True)
    for document in [*documents, aggregate]:
        basename = document["source"]["source_id"]
        write_generated(extracted / (basename + ".json"), json.dumps(document, ensure_ascii=False, indent=2) + "\n")
        write_generated(extracted / (basename + ".md"), markdown(document))
    summary = {"schema_version": SCHEMA_VERSION, "extractor_version": EXTRACTOR_VERSION, "selection_sha256": selection_hash, "course_id": selected.get("course_id"), "module_id": selected.get("module_id"), "approved_for_indexing": False, "documents": [{"source": d["source"], "blocks": len(d["blocks"]), "characters": d["characters"], "warnings": len(d["warnings"]), "json": f"extracted/{d['source']['source_id']}.json", "markdown": f"extracted/{d['source']['source_id']}.md"} for d in [*documents, aggregate]]}
    write_generated(output / "selection.json", json.dumps({"selection_sha256": selection_hash, "selection": selected}, ensure_ascii=False, indent=2) + "\n")
    write_generated(output / "documents.json", json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    write_generated(output / "comparison.json", json.dumps(comparison, ensure_ascii=False, indent=2) + "\n")
    write_generated(output / "report.md", report_markdown(documents, aggregate, comparison, selection_hash))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--selection", type=Path, default=Path("knowledge/pilot-m1.json"))
    parser.add_argument("--source", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, default=Path("knowledge/work/pilot-m1"))
    args = parser.parse_args()
    try:
        result = prepare(args.selection, args.source, args.output)
    except (OSError, ValueError, KeyError, ET.ParseError, zipfile.BadZipFile) as error:
        parser.error(str(error))
    print(f"Prepared {len(result['documents'])} sources; approved 0; warnings {sum(d['warnings'] for d in result['documents'])}.")
    print(f"Report: {args.output.resolve() / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
