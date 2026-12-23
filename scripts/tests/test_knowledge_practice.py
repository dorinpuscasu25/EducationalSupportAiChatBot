import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from knowledge_build import make_chunks
from knowledge_practice import parse

GUIDE = '<!-- note -->\n# [4] Ghid\n\n## Prima\nText unu.\n\n## A doua\nText doi.\n'


class PracticeTests(unittest.TestCase):
    def test_each_situation_becomes_its_own_passage(self):
        document, = parse(GUIDE)
        self.assertEqual(document['module_id'], 4)
        self.assertEqual(document['metadata']['mentor_approval'], 'pending')
        chunks = make_chunks(document, document['blocks'], {'title': 'Ghid', 'kind': 'lesson'})
        self.assertEqual(len(chunks), 2)
        self.assertIn('Prima', chunks[0]['heading'])
        self.assertNotIn('Text doi', chunks[0]['content'])

    def test_refuses_undeclared_pay_links_and_contacts(self):
        for bad in ('dă-i la negru', 'banii în plic', 'https://docs.google.com/x', '0712345678', 'a@b.ro'):
            with self.assertRaises(ValueError):
                parse(GUIDE + bad)

    def test_refuses_text_without_a_situation(self):
        with self.assertRaises(ValueError):
            parse('# [4] Ghid\ntext')


if __name__ == '__main__':
    unittest.main()
