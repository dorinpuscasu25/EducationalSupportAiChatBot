"""Verify source preservation, DOCX structure and conservative comparisons."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
import zipfile
from xml.sax.saxutils import escape

SPEC = importlib.util.spec_from_file_location("knowledge_prepare", Path(__file__).parents[1] / "knowledge_prepare.py")
prepare = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def paragraph(text, properties=""):
    return f'<w:p>{properties}<w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def write_docx(path, body, extra=None):
    parts = {"word/document.xml": f'<w:document xmlns:w="{W}" xmlns:r="{R}"><w:body>{body}<w:sectPr/></w:body></w:document>'}
    parts.update(extra or {})
    with zipfile.ZipFile(path, "w") as archive:
        for name, value in parts.items():
            archive.writestr(name, value)


def entry(path, relative, lesson=None):
    data = {"source_id": hashlib.sha256(relative.encode()).hexdigest(), "path": relative, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    if lesson is not None:
        data["lesson_id"] = lesson
    return data


class PreparationTests(unittest.TestCase):
    def test_extract_preserves_paragraph_table_and_hyperlink_order(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "source.docx"
            link = '<w:p><w:hyperlink r:id="rId1"><w:r><w:t>Ghidul complet</w:t></w:r></w:hyperlink></w:p>'
            table = '<w:tbl><w:tr><w:tc>' + paragraph('Nume') + '</w:tc><w:tc>' + paragraph('Valoare') + '</w:tc></w:tr><w:tr><w:tc>' + paragraph('Timp') + '</w:tc><w:tc>' + paragraph('30 minute') + '</w:tc></w:tr></w:tbl>'
            write_docx(path, paragraph('LECȚIA 1') + paragraph('Înainte de tabel') + table + link + paragraph('După tabel'), {"word/_rels/document.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://example.com/ghid" TargetMode="External"/></Relationships>'})
            first = prepare.extract_docx(path)
            second = prepare.extract_docx(path)
            blocks = first["blocks"]
            self.assertEqual([b["type"] for b in blocks], ["heading", "paragraph", "table", "paragraph", "paragraph"])
            self.assertEqual(blocks[2]["rows"][1]["cells"][1]["text"], "30 minute")
            self.assertEqual(blocks[3]["links"][0]["target"], "https://example.com/ghid")
            self.assertEqual(first["text"], 'LECȚIA 1\n\nÎnainte de tabel\n\nNume | Valoare\nTimp | 30 minute\n\nGhidul complet\n\nDupă tabel')
            self.assertEqual(first, second)
            self.assertFalse(first["approved_for_indexing"])

    def test_numbered_and_bulleted_markers_and_explicit_breaks(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "lists.docx"
            numbering = f'<w:numbering xmlns:w="{W}"><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="3"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
            properties = '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr></w:pPr>'
            write_docx(path, paragraph('Primul pas', properties) + paragraph('Al doilea pas', properties) + '<w:p><w:r><w:t>Coloana</w:t><w:tab/><w:t>doi</w:t><w:br/><w:t>rând nou</w:t></w:r></w:p>', {"word/numbering.xml": numbering})
            result = prepare.extract_docx(path)
            self.assertEqual([b["numbering"]["marker"] for b in result["blocks"][:2]], ["3.", "4."])
            self.assertEqual(result["blocks"][2]["text"], 'Coloana\tdoi\nrând nou')

    def test_visual_and_unhandled_features_are_warned_not_approved(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "visual.docx"
            write_docx(path, '<w:p><w:r><w:t>Imagine</w:t><w:drawing><x:blip xmlns:x="http://schemas.openxmlformats.org/drawingml/2006/main" r:embed="rImg"/></w:drawing></w:r></w:p><w:altChunk r:id="rExternal"/>', {"word/media/image1.png": b'image', "word/header1.xml": f'<w:hdr xmlns:w="{W}">{paragraph("Antet original")}</w:hdr>', "word/_rels/document.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rImg" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/></Relationships>'})
            result = prepare.extract_docx(path)
            codes = {w["code"] for w in result["warnings"]}
            self.assertIn("visual_content_requires_review", codes)
            self.assertIn("unsupported_body_element", codes)
            self.assertIn("ancillary_part_requires_review", codes)
            self.assertEqual(result["ancillary_parts"][0]["text"], "Antet original")
            self.assertEqual(result["blocks"][0]["images"][0]["target"], "media/image1.png")

    def test_comparison_preserves_variants_and_unique_text(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            lesson, aggregate = root / "lesson.docx", root / "aggregate.docx"
            write_docx(lesson, paragraph('LECȚIA 1') + paragraph('Șapte pași clari pentru echipa ta.') + paragraph('Această explicație există numai în lecția individuală.'))
            write_docx(aggregate, paragraph('LECTIA 1') + paragraph('Sapte pasi clari pentru echipa ta.') + paragraph('Acest paragraf suplimentar este păstrat pentru comparație.'))
            result = prepare.compare([prepare.extract_docx(lesson)], prepare.extract_docx(aggregate))
            self.assertEqual(result["aggregate_lesson_segments"][0]["lesson_id"], 1)
            self.assertEqual(len(result["aggregate_non_exact_passages"]), 1)
            self.assertIn('suplimentar', result["aggregate_non_exact_passages"][0]["text"])
            self.assertEqual(len(result["lessons"][0]["non_exact_lesson_passages"]), 1)
            self.assertIn('individuală', result["lessons"][0]["non_exact_lesson_passages"][0]["text"])
            self.assertFalse(result["approved_for_indexing"])

    def test_prepare_validates_hashes_and_does_not_change_sources(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source, output = root / "data", root / "prepared"
            source.mkdir()
            lesson, aggregate = source / "lesson.docx", source / "aggregate.docx"
            write_docx(lesson, paragraph('LECȚIA 1') + paragraph('Material verificabil.'))
            write_docx(aggregate, paragraph('LECȚIA 1') + paragraph('Material verificabil.') + paragraph('Extra.'))
            selection = root / "selection.json"
            selected = {"schema_version": 1, "lessons": [entry(lesson, lesson.name, 1)], "aggregate_to_compare": entry(aggregate, aggregate.name)}
            selection.write_text(json.dumps(selected))
            before = {p.name: p.read_bytes() for p in source.iterdir()}
            result = prepare.prepare(selection, source, output)
            self.assertEqual(len(result["documents"]), 2)
            self.assertFalse(result["approved_for_indexing"])
            first_output = {p.relative_to(output).as_posix(): p.read_bytes() for p in output.rglob('*') if p.is_file()}
            prepare.prepare(selection, source, output)
            self.assertEqual(first_output, {p.relative_to(output).as_posix(): p.read_bytes() for p in output.rglob('*') if p.is_file()})
            self.assertEqual(before, {p.name: p.read_bytes() for p in source.iterdir()})
            selected["lessons"][0]["sha256"] = '0' * 64
            selection.write_text(json.dumps(selected))
            with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                prepare.prepare(selection, source, root / "unwritten")
            self.assertFalse((root / "unwritten").exists())

    def test_generated_hardlink_cannot_overwrite_original(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source, output = root / "data", root / "output"
            source.mkdir()
            output.mkdir()
            original = source / "original.docx"
            original.write_bytes(b"source must stay intact")
            linked_output = output / "report.md"
            os.link(original, linked_output)
            prepare.write_generated(linked_output, "new report")
            self.assertEqual(original.read_bytes(), b"source must stay intact")
            self.assertEqual(linked_output.read_text(), "new report")

    def test_path_traversal_source_symlinks_and_overlap_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = root / "data"
            source.mkdir()
            path = source / "lesson.docx"
            write_docx(path, paragraph('Test'))
            candidate = entry(path, path.name)
            for name in ('../lesson.docx', '/tmp/lesson.docx', 'sub/./lesson.docx', 'sub\\lesson.docx'):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    prepare.checked_source(source, {**candidate, "path": name})
            (source / "link.docx").symlink_to(path)
            with self.assertRaisesRegex(ValueError, 'symlink'):
                prepare.checked_source(source, {**candidate, "path": 'link.docx'})
            selection = root / "selection.json"
            selection.write_text('{}')
            for output in (source, source / 'output', root):
                with self.subTest(output=output), self.assertRaises(ValueError):
                    prepare.check_output(source, output, selection)
            output = root / 'output'
            output.mkdir()
            (output / 'report.md').symlink_to(path)
            with self.assertRaisesRegex(ValueError, 'symlink'):
                prepare.check_output(source, output, selection)
            alias = root / 'alias'
            alias.symlink_to(source, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'symlink'):
                prepare.check_output(alias, root / 'other', selection)


if __name__ == '__main__':
    unittest.main()
