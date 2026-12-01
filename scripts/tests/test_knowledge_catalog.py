"""Regression tests for read-only catalog preparation."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("knowledge_catalog", Path(__file__).parents[1] / "knowledge_catalog.py")
catalog = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(catalog)


class CatalogTests(unittest.TestCase):
    def test_module_and_lesson_normalization_preserves_original_path(self):
        relative = Path("MODULE CURS  3/M7 MOTIVAREA ANGAJATILOR /M7 LECȚIA 5.docx")
        self.assertEqual(catalog.infer_location(relative)["module_id"], 7)
        self.assertEqual(catalog.infer_location(relative)["lesson_id"], 5)
        self.assertEqual(catalog.display_title(relative), "M7 LECȚIA 5")
        self.assertEqual(catalog.classify(relative)["role"], "official_lesson")

    def test_lesson_numbers_followed_by_underscores(self):
        cases = [
            ("M1 MANAGEMENTUL PRIORITATILOR/M1 LECTIA 1_.docx", 1, 1),
            ("M1 MANAGEMENTUL PRIORITATILOR/M1 LECTIA 7_.docx", 1, 7),
            ("M7 MOTIVAREA ANGAJATILOR/M7 LECȚIA 1_.docx", 7, 1),
            ("M7 MOTIVAREA ANGAJATILOR/M7 LECȚIA 7_.docx", 7, 7),
        ]
        for name, module_id, lesson_id in cases:
            with self.subTest(name=name):
                relative = Path(name)
                location = catalog.infer_location(relative)
                self.assertEqual(location["module_id"], module_id)
                self.assertEqual(location["lesson_id"], lesson_id)
                self.assertFalse(location["location_ambiguous"])
                self.assertEqual(catalog.classify(relative)["role"], "official_lesson")
        ambiguous = catalog.infer_location(Path("M4 CONTROL/LECTIA 3_-6/Tabel.xlsx"))
        self.assertIsNone(ambiguous["lesson_id"])
        self.assertTrue(ambiguous["location_ambiguous"])

    def test_ambiguous_ranges_and_conflicting_locations_are_not_assigned(self):
        for relative in [Path("M4 CONTROL FINANCIAR/LECTIA 3-6/Tabel.xlsx"), Path("M4 CONTROL FINANCIAR/LECTIA 1 SI 2/Tabel.xlsx"), Path("M4 CONTROL/M4 LECTIA 2/M4 LECTIA 3.docx")]:
            self.assertIsNone(catalog.infer_location(relative)["lesson_id"])
            self.assertTrue(catalog.infer_location(relative)["location_ambiguous"])
        self.assertIsNone(catalog.infer_location(Path("M4 TEST/M5 LECTIA 3.docx"))["module_id"])

    def test_private_ai_archived_and_responses_never_enter_first_corpus(self):
        paths = [
            "AI BOT/messaje grupuri private/messages.html",
            "AI BOT/messaje grupuri private/audio.ogg",
            "AI BOT/gpt/Profil ideal.pdf",
            "M4 CONTROL FINANCIAR/TEME DE CASA/vechi/2025 COSTURI.xlsx",
            "AI BOT/Necesar.docx",
            "M3 PLANIFICARE/Analiza (răspunsuri).xlsx",
        ]
        for path in paths:
            with self.subTest(path=path):
                result = catalog.classify(Path(path))
                self.assertEqual(result["proposed_status"], "excluded")
                self.assertFalse(result["approved"])
        self.assertEqual(catalog.classify(Path(paths[1]))["role"], "audio")

    def test_roles_and_preparation_stages(self):
        cases = {
            "M1 PRIORITATI/all in one.docx": ("aggregate", "review"),
            "M1 PRIORITATI/PDF lectii/Lectie 1 M1.pdf": ("presentation", "review"),
            "M1 PRIORITATI/BIBLIOGRAFIE/Copy of Timp.docx": ("bibliography", "review"),
            "M6 ECHIPA/DOCUMENTE/MODEL REGULAMENT.docx": ("template", "review"),
            "M6 ECHIPA/TEMA DE CASA/FISA POST.docx": ("worksheet", "review"),
            "M4 CONTROL/Costuri.xlsx": ("spreadsheet", "pending"),
            "M4 CONTROL/calcul pret.png": ("image", "pending"),
            "CURSURI/Video 1.mp4": ("video", "pending"),
        }
        for path, expected in cases.items():
            with self.subTest(path=path):
                result = catalog.classify(Path(path))
                self.assertEqual((result["role"], result["proposed_status"]), expected)
                self.assertFalse(result["approved"])

    def test_inventory_is_read_only_hides_temporary_files_and_detects_duplicates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / "data", root / "catalog"
            source.mkdir()
            for name, content in {"M1 LECTIA 1.docx": b"same", "Copy.docx": b"same", "empty.pdf": b"", ".DS_Store": b"hidden", "~$Draft.docx": b"temp"}.items():
                (source / name).write_bytes(content)
            (source / ".hidden").mkdir()
            (source / ".hidden" / "ignore.txt").write_text("secret")
            (source / "link.docx").symlink_to(source / "Copy.docx")
            before = {str(p.relative_to(source)): p.read_bytes() for p in source.rglob("*") if p.is_file() and not p.is_symlink()}
            summary = catalog.build_catalog(source, output)
            self.assertEqual(summary["total_files"], 3)
            self.assertEqual(summary["empty_files"], 1)
            self.assertEqual(summary["duplicate_groups"], 1)
            self.assertEqual(summary["duplicate_extra_copies"], 1)
            self.assertEqual(summary["approved_files"], 0)
            self.assertEqual(summary["warnings"][0]["reason"], "symlink_skipped")
            after = {str(p.relative_to(source)): p.read_bytes() for p in source.rglob("*") if p.is_file() and not p.is_symlink()}
            self.assertEqual(before, after)
            records = [json.loads(line) for line in (output / "manifest.jsonl").read_text().splitlines()]
            self.assertTrue(all(not r["approved"] for r in records))
            self.assertEqual(len(json.loads((output / "duplicates.json").read_text())), 1)
            self.assertTrue((output / "report.md").is_file())
            # Regeneration only replaces catalog outputs.
            self.assertEqual(catalog.build_catalog(source, output)["total_files"], 3)

    def test_source_output_overlap_and_symlink_outputs_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "data"
            source.mkdir()
            for output in [source, source / "generated", root]:
                with self.subTest(output=output):
                    with self.assertRaises(ValueError):
                        catalog.build_catalog(source, output)
            alias = root / "alias"
            alias.symlink_to(source, target_is_directory=True)
            with self.assertRaises(ValueError):
                catalog.build_catalog(source, alias / "catalog")
            output = root / "catalog"
            output.mkdir()
            (source / "course.txt").write_text("preserve")
            (output / "manifest.jsonl").symlink_to(source / "course.txt")
            with self.assertRaises(ValueError):
                catalog.build_catalog(source, output)
            self.assertEqual((source / "course.txt").read_text(), "preserve")


if __name__ == "__main__":
    unittest.main()
