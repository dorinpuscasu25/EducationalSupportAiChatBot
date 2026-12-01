#!/usr/bin/env python3
"""Prepare a local review corpus without network calls, approvals, or indexing."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import importlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from urllib.parse import unquote, urlparse

SCHEMA_VERSION = 1
TEXT_EXTENSIONS = {'.docx', '.pdf', '.xlsx', '.txt', '.md', '.png', '.jpg', '.jpeg'}
MEDIA_EXTENSIONS = {'.ogg', '.mp3', '.wav', '.m4a', '.mp4', '.mov', '.mkv', '.webm'}
PROTECTED_FLAGS = {'private_source', 'ai_generated_example', 'student_responses', 'archived_folder'}
ROLE_PRIORITY = {'official_lesson': 0, 'worksheet': 1, 'template': 2, 'presentation': 3,
                 'bibliography': 4, 'unknown': 5, 'aggregate': 6}


def normal(text: str) -> str:
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', text).casefold()).strip()


def word_normal(text: str) -> str:
    return re.sub(r'[^\w]+', ' ', normal(text)).strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def stable_block(source_id: str, ordinal: int, text: str, **fields) -> dict:
    block_id = hashlib.sha256((source_id + ':' + str(ordinal) + ':' + text).encode()).hexdigest()
    return {'block_id': block_id, 'ordinal': ordinal, 'type': 'paragraph', 'text': text, **fields}


def source_path(source: Path, relative: str) -> Path:
    relative_path = Path(relative)
    if relative_path.is_absolute() or '..' in relative_path.parts:
        raise ValueError('Catalog source path must be relative and cannot contain ..')
    path = source / relative_path
    if source not in path.resolve().parents:
        raise ValueError('Catalog source path escapes the source directory')
    if any(part.is_symlink() for part in [path, *path.parents] if part != source.parent):
        raise ValueError('Symbolic links are not accepted as catalog sources')
    if not path.is_file():
        raise ValueError('Catalog source is not a regular file')
    return path


def validate_directories(source: Path, output: Path) -> tuple[Path, Path]:
    source, output = source.resolve(), output.resolve()
    if not source.is_dir():
        raise ValueError('Source directory does not exist')
    if source == output or source in output.parents or output in source.parents:
        raise ValueError('Source and output directories cannot overlap')
    if output.exists() and not output.is_dir():
        raise ValueError('Output must be a directory')
    return source, output


def safe_write(output: Path, relative: str, content: str) -> None:
    target = output / relative
    if target.is_symlink() or any(p.is_symlink() for p in target.parents if p != output.parent):
        raise ValueError('Refusing to write through a symbolic link')
    if target.exists() and (not target.is_file() or target.stat().st_nlink > 1):
        raise ValueError('Generated output must be a regular file without hard links')
    if output not in target.resolve().parents:
        raise ValueError('Output path escapes destination')
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding='utf-8')


def dump_json(output: Path, relative: str, value) -> None:
    safe_write(output, relative, json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def protected(record: dict) -> bool:
    return bool(PROTECTED_FLAGS.intersection(record.get('flags', []))) or record.get('role') in {
        'private_conversation', 'ai_example', 'internal_brief'
    } or record.get('proposed_status') == 'excluded'


def extract_docx(path: Path, record: dict) -> dict:
    module = importlib.import_module('knowledge_prepare')
    return module.extract_docx(path, record)


def ocr_image(path: Path, languages: str = 'ron+eng') -> tuple[str, list]:
    if not shutil.which('tesseract'):
        return '', [{'code': 'ocr_unavailable', 'detail': 'tesseract is not installed'}]
    result = subprocess.run(['tesseract', str(path), 'stdout', '-l', languages],
                            capture_output=True, text=True, timeout=120)
    if result.returncode:
        return '', [{'code': 'ocr_failed', 'detail': result.stderr[-500:]}]
    return result.stdout.strip(), [{'code': 'ocr_text_requires_review'}]


def text_corruption(text: str) -> dict:
    controls = sum(ord(character) < 32 and character not in '\t\r\n' for character in text)
    replacements = text.count('\ufffd')
    cid_artifacts = len(re.findall(r'\(cid:\d+\)', text))
    private_glyphs = sum(0xE000 <= ord(character) <= 0xF8FF for character in text)
    return {'controls': controls, 'replacements': replacements, 'cid_artifacts': cid_artifacts,
            'private_glyphs': private_glyphs,
            'corrupt': bool(controls or replacements or cid_artifacts >= 3 or private_glyphs >= max(3, len(text) // 100))}


def extract_pdf(path: Path, record: dict, enable_ocr: bool = False) -> dict:
    from pypdf import PdfReader
    reader = PdfReader(path)
    blocks, warnings, low_pages, corrupted_pages = [], [], [], []
    for page_number, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or '').strip()
        corruption = text_corruption(text)
        if corruption['corrupt']:
            corrupted_pages.append(page_number)
        if len(text) < 40:
            low_pages.append(page_number)
        if len(text) < 40 or corruption['corrupt']:
            # Sparse pages may be covers or diagrams, not necessarily scans.
            if enable_ocr and shutil.which('pdftoppm') and shutil.which('tesseract'):
                with tempfile.TemporaryDirectory(prefix='knowledge-pdf-') as temp:
                    prefix = Path(temp) / 'page'
                    render = subprocess.run(['pdftoppm', '-f', str(page_number), '-l', str(page_number),
                                             '-singlefile', '-r', '160', '-png', str(path), str(prefix)],
                                            capture_output=True, text=True, timeout=120)
                    if render.returncode == 0:
                        ocr, notes = ocr_image(prefix.with_suffix('.png'))
                        warnings.extend({'page': page_number, **note} for note in notes)
                        if len(ocr) > len(text):
                            text = ocr
                    else:
                        warnings.append({'code': 'pdf_render_failed', 'page': page_number})
        if text:
            blocks.append(stable_block(record['source_id'], len(blocks), text,
                                       type='page', page=page_number))
    if corrupted_pages:
        warnings.append({'code': 'corrupted_pdf_text_pages', 'pages': corrupted_pages})
    if low_pages:
        warnings.append({'code': 'low_text_pages', 'pages': low_pages,
                         'detail': 'May be covers, images or scans; requires visual review.'})
    return {'blocks': blocks, 'text': '\n\n'.join(b['text'] for b in blocks),
            'pages': len(reader.pages), 'low_text_pages': low_pages, 'corrupted_text_pages': corrupted_pages, 'warnings': warnings}


def descriptive_label(text: str) -> bool:
    """Restrict public spreadsheet guides to short, generic instructional labels."""
    folded = normal(text)
    if not 2 <= len(text) <= 180 or '@' in text or 'http' in folded:
        return False
    if any(word in folded for word in ['numele tau', 'numele tău', 'numele afacerii', 'telefon', 'email', 'e-mail']):
        return False
    return bool(re.search(r'\b(venit\w*|cheltu\w*|cost\w*|profit\w*|salari\w*|buget\w*|total\w*|pret\w*|preț\w*|servici\w*|ore|minute|timp\w*|sarcin\w*|activit\w*|client\w*|procent\w*|material\w*|instruct\w*|instruc\w*|complete\w*|exempl\w*|indicator\w*|rentabil\w*|econom\w*|invest\w*|obiectiv\w*|saptaman\w*|săptămân\w*|lunar\w*|anual\w*)\b', folded))


def safe_formula_sample(formula: str) -> bool:
    # Exclude strings, external workbook links, URLs and named-range-only expressions.
    if any(token in formula for token in ('\"', "'", '[', ']', '://', '@')):
        return False
    if not re.fullmatch(r'[=A-Za-z0-9_.$()+*/^<>=,:; !%\-]+', formula):
        return False
    return bool(re.search(r'\$?[A-Z]{1,3}\$?\d+', formula))


def extract_spreadsheet(path: Path, record: dict) -> dict:
    from openpyxl import load_workbook
    workbook = load_workbook(path, read_only=True, data_only=False)
    blocks, sheets = [], []
    warnings = [{'code': 'spreadsheet_formulas_not_recalculated',
                 'detail': 'Descriptions preserve references, not evaluated results; source formulas may need repair.'},
                {'code': 'spreadsheet_inputs_not_published',
                 'detail': 'Literal amounts, personal entries and row records are intentionally omitted from the public guide.'}]
    try:
        for sheet in workbook:
            formulas, labels, nonempty, numeric, error_cells = [], [], 0, 0, []
            first_labels = []
            for row in sheet:
                for cell in row:
                    value = cell.value
                    if value is None:
                        continue
                    nonempty += 1
                    if cell.data_type == 'f':
                        # Keep full formula evidence locally, outside the guide text.
                        formulas.append({'cell': cell.coordinate, 'formula': str(value)})
                    elif cell.data_type == 'e':
                        error_cells.append({'cell': cell.coordinate, 'error': str(value)})
                    elif isinstance(value, str):
                        text = re.sub(r'\s+', ' ', value).strip()
                        if descriptive_label(text):
                            labels.append({'cell': cell.coordinate, 'label': text})
                            if len(first_labels) < 50 and text not in [x['label'] for x in first_labels]:
                                first_labels.append({'cell': cell.coordinate, 'label': text})
                    elif isinstance(value, (int, float)):
                        numeric += 1
            info = {'name': sheet.title, 'nonempty_cells': nonempty, 'numeric_input_count': numeric,
                    'formula_count': len(formulas), 'formulas': formulas,
                    'labels': labels, 'stored_errors': error_cells}
            sheets.append(info)
            text = ['Instrument de lucru: ' + record['display_title'] + '.',
                    'Foaia: ' + sheet.title + '.',
                    'Folosește fișierul original pentru completare și calcul. Nu prelua valorile unui exemplu drept valori pentru afacerea ta.',
                    'În această foaie sunt ' + str(len(formulas)) + ' celule cu formule. Rezultatele nu au fost recalculate în pregătirea corpusului.']
            if first_labels:
                text.append('Câmpuri și etichete identificate în original:')
                text.extend(item['cell'] + ': ' + item['label'] for item in first_labels)
            if formulas:
                text.append('Celule cu formule, de verificat în fișier: ' + ', '.join(item['cell'] for item in formulas[:50]) + '.')
                text.append('Nu înlocui formulele înainte să verifici instrucțiunile și legăturile dintre foi.')
                screened = [item for item in formulas if safe_formula_sample(item['formula'])][:20]
                if screened:
                    text.append('Exemple de relații de calcul din original, fără rezultate recalculate:')
                    text.extend(item['cell'] + ': ' + item['formula'] for item in screened)
                    text.append('Coordonatele se referă la foaia indicată mai sus; procentele sau constantele dintr-un exemplu nu sunt recomandări universale.')
            if error_cells:
                warnings.append({'code': 'stored_spreadsheet_errors', 'sheet': sheet.title,
                                 'cells': [c['cell'] for c in error_cells]})
            blocks.append(stable_block(record['source_id'], len(blocks), '\n'.join(text),
                                       type='spreadsheet_guide', sheet=sheet.title,
                                       cells=[x['cell'] for x in first_labels]))
    finally:
        workbook.close()
    return {'blocks': blocks, 'text': '\n\n'.join(b['text'] for b in blocks),
            'sheets': sheets, 'warnings': warnings}


class Node:
    def __init__(self, tag='', attrs=None):
        self.tag, self.attrs, self.children = tag, dict(attrs or []), []

    def has_class(self, value):
        return value in self.attrs.get('class', '').split()

    def descendants(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.descendants()

    def text(self):
        if self.tag in {'script', 'style'}:
            return ''
        text = ''.join(child.text() if isinstance(child, Node) else child for child in self.children)
        return text + ('\n' if self.tag in {'br', 'p', 'div', 'tr'} else '')


class TelegramParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node('root')
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, attrs)
        self.stack[-1].children.append(node)
        if tag not in {'br', 'img', 'input', 'meta', 'link', 'hr', 'source', 'wbr'}:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def find_class(node: Node, name: str) -> Node | None:
    return next((child for child in node.descendants() if child.has_class(name)), None)


def extract_private_messages(path: Path, record: dict, media_lookup: dict[str, list[str]]) -> tuple[list, dict]:
    parser = TelegramParser()
    parser.feed(path.read_text(encoding='utf-8', errors='replace'))
    header = find_class(parser.root, 'page_header')
    group_name = re.sub(r'\s+', ' ', header.text()).strip() if header else record['path']
    group_id = hashlib.sha256(('telegram:' + normal(group_name)).encode()).hexdigest()
    messages, last_sender, missing_media = [], None, []
    for node in parser.root.descendants():
        if not (node.has_class('message') and node.has_class('default')):
            continue
        sender_node = find_class(node, 'from_name')
        if sender_node:
            last_sender = re.sub(r'\s+', ' ', sender_node.text()).strip()
        elif not node.has_class('joined'):
            last_sender = None
        date_node = find_class(node, 'date')
        text_node = find_class(node, 'text')
        reply_node = find_class(node, 'reply_to')
        reply = None
        if reply_node:
            link = next((n for n in reply_node.descendants() if n.tag == 'a'), None)
            if link:
                match = re.search(r'(?:go_to_message|message)(-?\d+)', link.attrs.get('href', ''))
                if match:
                    reply = match.group(1)
        audio_links = []
        all_links = []
        for link in node.descendants():
            if link.tag != 'a':
                continue
            href = link.attrs.get('href', '')
            all_links.append({'href': href, 'text': re.sub(r'\s+', ' ', link.text()).strip()})
            basename = Path(unquote(urlparse(href).path)).name
            if Path(basename).suffix.lower() in {'.ogg', '.mp3', '.wav', '.m4a'}:
                candidates = media_lookup.get(basename, [])
                audio_links.append({'href': href, 'basename': basename, 'resolved_paths': candidates,
                                    'resolution': 'unique' if len(candidates) == 1 else ('missing' if not candidates else 'ambiguous')})
                if not candidates:
                    missing_media.append(basename)
        message_id = re.sub(r'^message', '', node.attrs.get('id', ''))
        messages.append({'group_id': group_id, 'group_name': group_name, 'export_path': record['path'],
                         'source_id': record['source_id'], 'message_id': message_id,
                         'sender': last_sender, 'datetime': date_node.attrs.get('title') if date_node else None,
                         'reply_to': reply, 'text': text_node.text().strip() if text_node else '',
                         'audio': audio_links, 'links': all_links,
                         'approved_for_indexing': False, 'access': 'private_raw'})
    return messages, {'group_id': group_id, 'group_name': group_name, 'message_count': len(messages),
                      'missing_audio_references': missing_media,
                      'warning': 'Sender roles and reply chains require editorial validation; no message is approved.'}


def make_document(record: dict, extracted: dict) -> dict:
    content = extracted.get('text', '').strip()
    module = record.get('module_id')
    category = ('Modulul ' + str(module) + ' — ' + (record.get('module_title') or '')).strip(' —') if module else 'Materiale suplimentare'
    return {'schema_version': SCHEMA_VERSION, 'source_id': record['source_id'], 'path': record['path'],
            'sha256': record['sha256'], 'title': record['display_title'], 'module_id': module,
            'lesson_id': record.get('lesson_id'), 'role': record['role'], 'category': category,
            'content': content, 'blocks': extracted.get('blocks', []),
            'metadata': {'access': 'common_candidate', 'role': record['role'],
                         'flags': record.get('flags', []), 'warnings': extracted.get('warnings', []),
                         'original_content_chars': len(content), 'processor_version': 'corpus-v1',
                         'pages': extracted.get('pages'),
                         'sheets': [{'name': s['name'], 'formula_count': s['formula_count']} for s in extracted.get('sheets', [])]},
            'approved_for_indexing': False,
            'candidate_for_indexing': bool(content) and not protected(record),
            'review_reason': 'Text extras local; verifică proveniența, informațiile personale și actualitatea înainte de aprobare.',
            'source_links': [{'source_id': record['source_id'], 'path': record['path'], 'sha256': record['sha256']}]}


def deduplicate_documents(documents: list[dict]) -> list[dict]:
    """Remove only long, exactly normalized repetitions, retaining local originals."""
    aliases, seen = [], {}
    lesson_texts = defaultdict(list)
    for document in documents:
        if document['role'] == 'official_lesson':
            lesson_texts[document.get('module_id')].append({'source_id': document['source_id'], 'text': word_normal(document['content'])})
    for document in sorted(documents, key=lambda d: (ROLE_PRIORITY.get(d['role'], 5), d['path'])):
        kept, duplicates = [], []
        for block in document['blocks']:
            text = block.get('text', '').strip()
            key = normal(text)
            duplicate = seen.get(key) if len(key) >= 160 else None
            if not duplicate and document['role'] == 'aggregate' and len(key) >= 160:
                words = word_normal(text)
                match = next((lesson for lesson in lesson_texts[document.get('module_id')] if words in lesson['text']), None)
                if match:
                    duplicate = {'source_id': match['source_id'], 'block_id': None}
            if duplicate:
                item = {'source_id': document['source_id'], 'block_id': block.get('block_id'),
                        'duplicate_of': duplicate, 'method': 'exact_normalized_text'}
                aliases.append(item)
                duplicates.append(item)
            else:
                kept.append(block)
                if len(key) >= 160:
                    seen[key] = {'source_id': document['source_id'], 'block_id': block.get('block_id')}
        document['metadata']['deduplicated_blocks'] = duplicates
        document['metadata']['retained_blocks'] = len(kept)
        document['blocks'] = kept
        document['content'] = '\n\n'.join(b['text'] for b in kept).strip()
        if not document['content']:
            document['candidate_for_indexing'] = False
            document['review_reason'] = 'Conținutul extras se repetă integral în alte materiale; vezi proveniența și extrasul original.'
        elif document['role'] == 'aggregate':
            document['review_reason'] = 'Supliment extras din agregat după eliminarea repetițiilor exacte; variantele similare necesită comparație editorială.'
    return aliases


def build_corpus(source: Path, catalog: Path, output: Path, enable_ocr: bool = False) -> dict:
    source, output = validate_directories(source, output)
    records = [json.loads(line) for line in catalog.read_text(encoding='utf-8').splitlines() if line.strip()]
    if len({r['source_id'] for r in records}) != len(records) or len({r['path'] for r in records}) != len(records):
        raise ValueError('Catalog contains duplicate paths or source IDs')
    media_lookup = defaultdict(list)
    for record in records:
        if record['extension'] in MEDIA_EXTENSIONS:
            media_lookup[Path(record['path']).name].append(record['path'])
    documents, statuses, private_messages, private_exports, media = [], [], [], [], []
    for record in records:
        status = {'source_id': record['source_id'], 'path': record['path'], 'role': record['role'],
                  'protected': protected(record), 'approved_for_indexing': False}
        try:
            path = source_path(source, record['path'])
            if sha256(path) != record['sha256']:
                raise ValueError('Source hash changed since catalog generation')
            extension = record['extension']
            if extension in MEDIA_EXTENSIONS:
                status.update(status='pending_transcription', reason='Media requires separate transcription and contextual review.')
                media.append({**record, 'private': protected(record), 'status': 'pending_transcription'})
            elif extension == '.html':
                messages, info = extract_private_messages(path, record, media_lookup)
                private_messages.extend(messages)
                private_exports.append({'source_id': record['source_id'], 'path': record['path'], **info})
                status.update(status='protected_extracted', messages=len(messages), reason='Private conversation kept outside the common corpus.')
            elif extension in TEXT_EXTENSIONS:
                if extension == '.docx':
                    extracted = extract_docx(path, record)
                elif extension == '.pdf':
                    extracted = extract_pdf(path, record, enable_ocr)
                elif extension == '.xlsx':
                    extracted = extract_spreadsheet(path, record)
                elif extension in {'.txt', '.md'}:
                    text = path.read_text(encoding='utf-8')
                    extracted = {'text': text, 'blocks': [stable_block(record['source_id'], 0, text)], 'warnings': []}
                else:
                    text, warnings = ocr_image(path)
                    extracted = {'text': text, 'blocks': [stable_block(record['source_id'], 0, text, type='image_ocr')] if text else [],
                                 'warnings': warnings + [{'code': 'image_requires_visual_review'}]}
                folder = 'protected' if protected(record) else 'extracted'
                dump_json(output, folder + '/' + record['source_id'] + '.json', extracted)
                if not protected(record):
                    documents.append(make_document(record, extracted))
                status.update(status='protected_extracted' if protected(record) else ('extracted' if extracted.get('text', '').strip() else 'needs_review'),
                              characters=len(extracted.get('text', '')), warnings=extracted.get('warnings', []),
                              artifact=folder + '/' + record['source_id'] + '.json')
                if not extracted.get('text', '').strip():
                    status['reason'] = 'No readable text; original retained and requires manual/visual review.'
            else:
                status.update(status='unsupported', reason='Unsupported format; original retained.')
        except Exception as exc:
            status.update(status='error', reason=type(exc).__name__ + ': ' + str(exc))
        statuses.append(status)
    duplicate_aliases = deduplicate_documents(documents)
    for filename, values in [('documents.jsonl', documents), ('source_statuses.jsonl', statuses),
                             ('private_messages.jsonl', private_messages), ('media.jsonl', media)]:
        safe_write(output, filename, ''.join(json.dumps(item, ensure_ascii=False) + '\n' for item in values))
    dump_json(output, 'private_exports.json', private_exports)
    dump_json(output, 'duplicate_aliases.json', duplicate_aliases)
    missing_audio = sorted({name for e in private_exports for name in e['missing_audio_references']})
    summary = {'schema_version': SCHEMA_VERSION, 'generated_at': datetime.now(timezone.utc).isoformat(),
               'source': str(source), 'catalog': str(catalog.resolve()), 'source_files': len(records),
               'status_counts': dict(Counter(s['status'] for s in statuses)),
               'common_documents': len(documents), 'common_candidates': sum(d['candidate_for_indexing'] for d in documents),
               'approved_documents': 0, 'private_messages': len(private_messages),
               'private_exports': len(private_exports), 'media_files_pending_transcription': len(media),
               'missing_audio_reference_names': len(missing_audio), 'missing_audio_names': missing_audio,
               'duplicate_blocks': len(duplicate_aliases),
               'common_content_characters': sum(len(d['content']) for d in documents),
               'limitations': ['No content is approved or indexed.',
                               'Spreadsheet results were not recalculated; guides omit literal input values.',
                               'Sparse PDF pages and document images require visual/OCR review.',
                               'Only exact normalized repetitions are removed; semantic variants are preserved.',
                               'Private transcripts and AI feedback are not common knowledge.']}
    dump_json(output, 'summary.json', summary)
    lines = ['# Pregătirea locală a corpusului', '',
             f"Fișiere urmărite: **{len(records)}**. Documente comune extrase: **{len(documents)}**. Candidați pentru verificare: **{summary['common_candidates']}**.",
             'Documente aprobate sau indexate de acest proces: **0**.', '',
             '| Stare | Surse |', '|---|---:|']
    lines.extend(f'| {name} | {count} |' for name, count in sorted(summary['status_counts'].items()))
    lines.extend(['', '## Conținutul comun', '',
                  'Lecțiile individuale au prioritate la eliminarea repetițiilor exacte. Conținutul original extras rămâne în `extracted/`, inclusiv pentru documentele agregate.',
                  'Fișierele de calcul sunt descrise prin foi, etichete și coordonate. Valorile introduse nu sunt publicate în ghid, iar formulele nu sunt recalculate.',
                  'Prezența în `documents.jsonl` nu înseamnă aprobare. `approved_for_indexing` este fals pentru fiecare document.',
                  '', '## Conversații și media', '',
                  f"Au fost reconstruite **{len(private_messages)}** mesaje din **{len(private_exports)}** exporturi. Datele rămân în `private_messages.jsonl`, în afara corpusului comun.",
                  f"Înregistrări de transcris: **{len(media)}**. Referințe la nume audio fără fișier: **{len(missing_audio)}**.",
                  'Rolul autorilor, răspunsurile și explicațiile reutilizabile se verifică separat. Nu indexăm mesaje private brute.',
                  '', '## Limite și următorul pas', '',
                  'Verificăm titlurile și pasajele unice, eventualele date personale, actualitatea materialelor și paginile vizuale. Sunt semnalate toate erorile în `source_statuses.jsonl`.',
                  'Aprobarea editorială, transcrierea, vectorizarea și scrierea în baza de date sunt etape separate.'])
    safe_write(output, 'report.md', '\n'.join(lines) + '\n')
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=Path('data'))
    parser.add_argument('--catalog', type=Path, default=Path('knowledge/work/catalog/manifest.jsonl'))
    parser.add_argument('--output', type=Path, default=Path('knowledge/work/corpus'))
    parser.add_argument('--ocr', action='store_true', help='Attempt local OCR only on sparse PDF pages when tools exist')
    args = parser.parse_args()
    try:
        summary = build_corpus(args.source, args.catalog, args.output, args.ocr)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps({key: value for key, value in summary.items() if key not in {'missing_audio_names', 'limitations'}}, ensure_ascii=False))
    return 1 if summary['status_counts'].get('error') else 0


if __name__ == '__main__':
    sys.exit(main())
