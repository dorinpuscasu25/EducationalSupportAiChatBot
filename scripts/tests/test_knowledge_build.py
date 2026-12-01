"""Offline tests for module labels, retired materials and deadline redaction."""

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).parents[1]))
SPEC = importlib.util.spec_from_file_location("knowledge_build", Path(__file__).parents[1] / "knowledge_build.py")
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)


def document(source_id, module_id, text, category="Modulul X — RAW"):
    return {"source_id": source_id, "path": f"M{module_id}/{source_id}.docx", "sha256": source_id * 4, "title": source_id,
            "module_id": module_id, "lesson_id": 1, "category": category, "role": "lesson", "content": text,
            "blocks": [{"block_id": source_id + "-b", "type": "paragraph", "text": text}], "metadata": {}}


def decision(doc, kind):
    blocks = build.doc_blocks(doc)
    return {"source_id": doc["source_id"], "sha256": doc["sha256"], "content_hash": build.checksum(blocks),
            "review": {"title": doc["title"], "kind": kind, "exclude": False, "exclude_block_ids": [], "contains_examples": False}}


class RedactionTests(unittest.TestCase):
    def test_dated_deadline_is_replaced(self):
        text = "După ce finalizezi tema, trimite-o. Termenul limită este 12.02 ora 15:00, ora Moscovei. Succes!"
        out = build.redact_cohort_details(text)
        self.assertNotIn("12.02", out)
        self.assertNotIn("Moscovei", out)
        self.assertIn(build.DEADLINE_NOTE, out)
        self.assertIn("Succes!", out)
        self.assertNotIn("25.03", build.redact_cohort_details("Tema se predă până pe 25.03.2026, la ora 18:00."))

    def test_ordinary_text_is_untouched(self):
        for text in ["Salariu lunar: de la 3.000 până la 7.000 lei.",
                     "Programări făcute până pe 15 ale lunii beneficiază de 20% reducere!",
                     "Stabilește un termen limită clar.",
                     "Tb să îmi dai anunțul până mâine la ora 10.",
                     "Termene de plată\n10.3.",
                     "3.5 Predarea responsabilităților",
                     "Negociază comisioanele POS – Orice 0.2% contează pe termen lung.",
                     "Returnează, în termen de 24 de ore, documentele de la punctul 2.1."]:
            self.assertEqual(build.redact_cohort_details(text), text)


class LabelTests(unittest.TestCase):
    def test_module_name_in_label(self):
        label = build.context_label(document("a", 2, "text"))
        self.assertIn("Modulul 2 — Mindset", label)
        self.assertEqual(build.module_label(10), "Modulul 10")


class BuildTests(unittest.TestCase):
    def test_build_names_modules_and_drops_mindset_worksheets(self):
        lesson = document("lesson", 2, "Relația cu banii. Termenul limită este 04.02 ora 15:00.")
        sheet = document("sheet", 2, "Fișa de lucru: scrie 10 motive.")
        other = document("other", 4, "Fișa de lucru pentru bugete.")
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "corpus.jsonl").write_text("".join(json.dumps(d) + "\n" for d in (lesson, sheet, other)))
            decisions = [decision(lesson, "presentation"), decision(sheet, "worksheet"), decision(other, "worksheet")]
            (tmp / "decisions.jsonl").write_text("".join(json.dumps(d) + "\n" for d in decisions))
            report = build.build_release(tmp / "corpus.jsonl", tmp / "decisions.jsonl", tmp / "out")
            release = json.loads((tmp / "out" / "release.json").read_text())
        by_id = {d["source_id"]: d for d in release["documents"]}
        self.assertEqual(set(by_id), {"lesson", "other"})
        self.assertEqual(by_id["lesson"]["category"], "Modulul 2 — Mindset")
        content = by_id["lesson"]["chunks"][0]["content"]
        self.assertIn("Mindset", content)
        self.assertNotIn("04.02", content)
        self.assertIn({"source_id": "sheet", "reason": "retired_material", "notes": [build.EXCLUDED_MATERIALS[(2, "worksheet")]]}, report["exclusions"])


if __name__ == "__main__":
    unittest.main()
