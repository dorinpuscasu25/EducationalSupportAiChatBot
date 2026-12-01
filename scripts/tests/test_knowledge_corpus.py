"""Tests for local corpus preparation and private/public boundaries."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).parents[1]
sys.path.insert(0, str(SCRIPTS))
SPEC = importlib.util.spec_from_file_location('knowledge_corpus', SCRIPTS / 'knowledge_corpus.py')
corpus = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(corpus)


class CorpusTests(unittest.TestCase):
    def record(self, path, content=b'test', role='unknown', flags=None):
        return {'source_id': hashlib.sha256(path.encode()).hexdigest(), 'path': path,
                'sha256': hashlib.sha256(content).hexdigest(), 'display_title': Path(path).stem,
                'extension': Path(path).suffix.lower(), 'role': role, 'flags': flags or [],
                'module_id': 1, 'module_title': 'Priorități', 'lesson_id': 1,
                'proposed_status': 'review'}

    def test_private_ai_archived_and_responses_are_protected(self):
        for flag in ['private_source', 'ai_generated_example', 'student_responses', 'archived_folder']:
            self.assertTrue(corpus.protected(self.record('file.docx', flags=[flag])))
        self.assertTrue(corpus.protected(self.record('file.docx', role='internal_brief')))
        self.assertFalse(corpus.protected(self.record('M1 LECTIA 1.docx', role='official_lesson')))

    def test_telegram_reply_audio_and_joined_sender_context(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'messages.html'
            path.write_text('''<div class="page_header"><div> Grup de mentorat </div></div>
<div class="message default clearfix" id="message10"><div class="date" title="01.01.2026 12:00 UTC+02:00">12:00</div><div class="from_name">Mentor</div><div class="text">Cum deleg?<br>Cu termen.</div></div>
<div class="message default joined" id="message11"><div class="reply_to"><a href="#go_to_message10">reply</a></div><a href="voice_messages/audio.ogg">voice</a><div class="text">Clarificare</div></div>
<div class="message default" id="message12"><div class="from_name">Student</div><a href="voice_messages/missing.ogg">voice</a></div>''')
            record = self.record('private/messages.html', path.read_bytes(), 'private_conversation')
            messages, info = corpus.extract_private_messages(path, record, {'audio.ogg': ['private/audio.ogg']})
            self.assertEqual(len(messages), 3)
            self.assertEqual(messages[1]['sender'], 'Mentor')
            self.assertEqual(messages[1]['reply_to'], '10')
            self.assertEqual(messages[1]['audio'][0]['resolution'], 'unique')
            self.assertEqual(messages[2]['audio'][0]['resolution'], 'missing')
            self.assertIn('missing.ogg', info['missing_audio_references'])
            self.assertIn('\n', messages[0]['text'])
            self.assertTrue(all(not m['approved_for_indexing'] for m in messages))

    def test_spreadsheet_guide_omits_literal_inputs_and_keeps_formula_evidence(self):
        try:
            from openpyxl import Workbook
        except ImportError:
            self.skipTest('openpyxl is not installed')
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'Costuri.xlsx'
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = 'Buget'
            sheet['A1'], sheet['B1'] = 'Venituri lunare', 'Cheltuieli lunare'
            sheet['A2'], sheet['B2'] = 987654321, 123456789
            sheet['C2'] = '=A2-B2'
            sheet['A3'] = 'Numele tau: Ana Popescu'
            sheet['B3'] = '#DIV/0!'
            workbook.save(path)
            record = self.record('M4/Costuri.xlsx', path.read_bytes(), 'spreadsheet')
            result = corpus.extract_spreadsheet(path, record)
            self.assertIn('A1: Venituri lunare', result['text'])
            self.assertNotIn('987654321', result['text'])
            self.assertIn('C2: =A2-B2', result['text'])
            self.assertNotIn('Ana Popescu', result['text'])
            self.assertEqual(result['sheets'][0]['formulas'][0], {'cell': 'C2', 'formula': '=A2-B2'})
            self.assertTrue(any(w['code'] == 'spreadsheet_formulas_not_recalculated' for w in result['warnings']))
            self.assertTrue(any(w['code'] == 'stored_spreadsheet_errors' for w in result['warnings']))

    def test_pdf_text_corruption_detects_broken_glyphs_but_not_normal_whitespace(self):
        self.assertFalse(corpus.text_corruption('Text normal\ncu\ttab și\rcarriage')['corrupt'])
        self.assertTrue(corpus.text_corruption('Text cu \x1b în loc de literă')['corrupt'])
        self.assertTrue(corpus.text_corruption('Înlocuire: \ufffd')['corrupt'])
        self.assertTrue(corpus.text_corruption('(cid:1) (cid:2) (cid:3)')['corrupt'])

    def test_formula_samples_exclude_strings_external_links_and_named_ranges(self):
        self.assertTrue(corpus.safe_formula_sample('=SUM(A2:A10)*0.5'))
        for formula in ['=HYPERLINK(\"https://example.com\",A2)', '=\"Ana\"&A2', "='Ana Popescu'!A2", '=[Other.xlsx]Sheet1!A2', '=PersonalSalary']:
            self.assertFalse(corpus.safe_formula_sample(formula), formula)

    def test_dedup_preserves_unique_content_and_original_metadata(self):
        shared = 'Acesta este un exemplu despre delegarea responsabilităților și comunicarea unui termen clar. ' * 4
        lesson_record = self.record('M1 LECTIA 1.docx', role='official_lesson')
        aggregate_record = self.record('all in one.docx', role='aggregate')
        lesson = corpus.make_document(lesson_record, {'text': shared, 'blocks': [corpus.stable_block(lesson_record['source_id'], 0, shared)]})
        unique = 'Această explicație apare numai în documentul agregat.'
        aggregate = corpus.make_document(aggregate_record, {'text': shared + '\n' + unique, 'blocks': [corpus.stable_block(aggregate_record['source_id'], 0, shared), corpus.stable_block(aggregate_record['source_id'], 1, unique)]})
        aliases = corpus.deduplicate_documents([lesson, aggregate])
        self.assertEqual(aggregate['content'], unique)
        self.assertEqual(len(aliases), 1)
        self.assertEqual(aliases[0]['duplicate_of']['source_id'], lesson_record['source_id'])
        self.assertGreater(aggregate['metadata']['original_content_chars'], len(aggregate['content']))
        self.assertFalse(lesson['approved_for_indexing'])

    def test_every_catalog_source_has_status_and_malformed_pdf_does_not_abort(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source, output = root / 'data', root / 'corpus'
            source.mkdir()
            values = [('lesson.txt', b'Lectie despre delegare.', 'official_lesson', []),
                      ('private.txt', b'PRIVATE MATERIAL', 'unknown', ['private_source']),
                      ('broken.pdf', b'not a pdf', 'presentation', []),
                      ('audio.ogg', b'audio', 'audio', ['private_source'])]
            records = []
            for path, data, role, flags in values:
                (source / path).write_bytes(data)
                records.append(self.record(path, data, role, flags))
            catalog = root / 'manifest.jsonl'
            catalog.write_text(''.join(json.dumps(r) + '\n' for r in records))
            before = {p.name: p.read_bytes() for p in source.iterdir()}
            summary = corpus.build_corpus(source, catalog, output)
            self.assertEqual(summary['source_files'], 4)
            self.assertEqual(sum(summary['status_counts'].values()), 4)
            self.assertEqual(summary['status_counts']['error'], 1)
            public = (output / 'documents.jsonl').read_text()
            self.assertNotIn('PRIVATE MATERIAL', public)
            self.assertEqual(before, {p.name: p.read_bytes() for p in source.iterdir()})

    def test_source_hash_change_path_traversal_and_output_overlap(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / 'data'
            source.mkdir()
            (source / 'file.txt').write_text('changed')
            record = self.record('file.txt', b'original')
            catalog = root / 'manifest.jsonl'
            catalog.write_text(json.dumps(record) + '\n')
            output = root / 'output'
            result = corpus.build_corpus(source, catalog, output)
            self.assertEqual(result['status_counts']['error'], 1)
            self.assertEqual(result['common_documents'], 0)
            with self.assertRaises(ValueError):
                corpus.validate_directories(source, source / 'output')
            with self.assertRaises(ValueError):
                corpus.source_path(source, '../outside.txt')
            (source / 'link.txt').symlink_to(source / 'file.txt')
            with self.assertRaises(ValueError):
                corpus.source_path(source, 'link.txt')
            (output / 'alias').symlink_to(source, target_is_directory=True)
            with self.assertRaises(ValueError):
                corpus.safe_write(output, 'alias/file.txt', 'overwrite')
            os.link(source / 'file.txt', output / 'hardlink.txt')
            with self.assertRaises(ValueError):
                corpus.safe_write(output, 'hardlink.txt', 'overwrite')
            self.assertEqual((source / 'file.txt').read_text(), 'changed')


if __name__ == '__main__':
    unittest.main()
