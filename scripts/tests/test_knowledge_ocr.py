"""Tests for offline OCR job provenance and merge boundaries."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

SCRIPTS = Path(__file__).parents[1]
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location('knowledge_ocr', SCRIPTS / 'knowledge_ocr.py')
ocr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ocr)


class OCRTests(unittest.TestCase):
    def test_asset_deduplication_and_batch_script_only_uses_hash_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp)
            assets = {}
            one = ocr.add_asset(output, assets, b'image-data', '.png')
            two = ocr.add_asset(output, assets, b'image-data', '.png')
            self.assertEqual(one, two)
            self.assertEqual(len(assets), 1)
            script = ocr.batch_script(list(assets.values()))
            self.assertIn('tesseract /ocr/images/' + one + '.png', script)
            self.assertIn('ron+eng+rus', script)
            with self.assertRaises(ValueError):
                ocr.add_asset(output, assets, b'image-data', '.emf')

    def test_plan_embedded_images_preserves_private_flags_and_source(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, corpus, output = root / 'data', root / 'corpus', root / 'ocr'
            source.mkdir()
            corpus.mkdir()
            path = source / 'lesson.docx'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('word/media/image1.png', b'first-image')
                archive.writestr('word/media/image2.emf', b'unsupported')
            before = path.read_bytes()
            source_id = 'source-1'
            record = {'source_id': source_id, 'path': 'lesson.docx', 'extension': '.docx',
                      'sha256': hashlib.sha256(before).hexdigest()}
            catalog = root / 'catalog.jsonl'
            catalog.write_text(json.dumps(record) + '\n')
            (corpus / 'source_statuses.jsonl').write_text(json.dumps({'source_id': source_id, 'protected': True}) + '\n')
            result = ocr.plan_ocr(source, catalog, corpus, output)
            self.assertEqual(result['assets'], 1)
            self.assertEqual(result['warnings'], 1)
            plan = json.loads((output / 'plan.json').read_text())
            self.assertTrue(plan['references'][0]['protected'])
            self.assertEqual(path.read_bytes(), before)

    def test_corrupt_page_is_replaced_with_clean_ocr_text(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            corpus, output = root / 'corpus', root / 'ocr'
            corpus.mkdir()
            (output / 'text').mkdir(parents=True)
            asset = 'c' * 64
            document = {'source_id': 'common', 'content': 'Convi\x1bgeri', 'blocks': [{'ordinal': 0, 'type': 'page', 'page': 1, 'text': 'Convi\x1bgeri'}], 'metadata': {'warnings': []}, 'candidate_for_indexing': True, 'approved_for_indexing': False}
            (corpus / 'documents.jsonl').write_text(json.dumps(document)+'\n')
            (output / 'text' / (asset+'.txt')).write_text('Convingeri limitative despre bani.')
            plan = {'corpus': str(corpus), 'references': [{'source_id': 'common', 'asset_id': asset, 'kind': 'pdf_page', 'page': 1, 'replace_corrupt_page': True, 'protected': False}]}
            (output / 'plan.json').write_text(json.dumps(plan))
            ocr.merge_ocr(corpus, output)
            result = json.loads((output / 'documents.ocr.jsonl').read_text())
            self.assertEqual(result['content'], 'Convingeri limitative despre bani.')
            self.assertEqual(result['blocks'][0]['type'], 'page_ocr')
            self.assertFalse(result['approved_for_indexing'])

    def test_merge_never_adds_protected_ocr_and_leaves_source_documents_unchanged(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            corpus, output = root / 'corpus', root / 'ocr'
            corpus.mkdir()
            (output / 'text').mkdir(parents=True)
            public_hash = 'a' * 64
            private_hash = 'b' * 64
            document = {'source_id': 'common', 'content': 'Lecție.', 'blocks': [], 'metadata': {'warnings': []},
                        'candidate_for_indexing': True, 'approved_for_indexing': False}
            original = json.dumps(document) + '\n'
            (corpus / 'documents.jsonl').write_text(original)
            (output / 'text' / (public_hash + '.txt')).write_text('Salarii 50%')
            (output / 'text' / (private_hash + '.txt')).write_text('PRIVATE VALUE')
            plan = {'corpus': str(corpus), 'references': [
                {'source_id': 'common', 'asset_id': public_hash, 'kind': 'pdf_page', 'page': 3, 'protected': False},
                {'source_id': 'private', 'asset_id': private_hash, 'kind': 'docx_image', 'part': 'word/media/image1.png', 'protected': True}]}
            (output / 'plan.json').write_text(json.dumps(plan))
            result = ocr.merge_ocr(corpus, output)
            self.assertEqual(result['recognized_references'], 2)
            self.assertEqual(result['protected_references'], 1)
            common = (output / 'documents.ocr.jsonl').read_text()
            self.assertIn('Salarii 50%', common)
            self.assertNotIn('PRIVATE VALUE', common)
            self.assertEqual((corpus / 'documents.jsonl').read_text(), original)
            self.assertFalse(json.loads(common)['approved_for_indexing'])


if __name__ == '__main__':
    unittest.main()
