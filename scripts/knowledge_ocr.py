#!/usr/bin/env python3
"""Plan offline OCR jobs and merge reviewed output candidates; never index data."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile

from knowledge_corpus import normal, safe_write, sha256, source_path, validate_directories, stable_block, text_corruption

SUPPORTED_IMAGES = {'.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.webp'}
MAX_IMAGE_BYTES = 50 * 1024 * 1024


def jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def write_json(output: Path, relative: str, value) -> None:
    safe_write(output, relative, json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def render_pdf_page(path: Path, page: int) -> bytes:
    executable = shutil.which('pdftoppm')
    if not executable:
        raise RuntimeError('pdftoppm is unavailable for sparse PDF page rendering')
    with tempfile.TemporaryDirectory(prefix='knowledge-ocr-page-') as temp:
        prefix = Path(temp) / 'page'
        result = subprocess.run([executable, '-f', str(page), '-l', str(page), '-singlefile',
                                 '-r', '150', '-png', str(path), str(prefix)],
                                capture_output=True, text=True, timeout=120)
        if result.returncode:
            raise RuntimeError('PDF page rendering failed: ' + result.stderr[-300:])
        return prefix.with_suffix('.png').read_bytes()


def add_asset(output: Path, assets: dict, payload: bytes, extension: str) -> str:
    output = output.resolve()
    if extension not in SUPPORTED_IMAGES:
        raise ValueError('Unsupported embedded image format: ' + extension)
    if not payload or len(payload) > MAX_IMAGE_BYTES:
        raise ValueError('Image is empty or exceeds the OCR asset size limit')
    asset_id = hashlib.sha256(payload).hexdigest()
    if asset_id not in assets:
        filename = asset_id + extension
        target = output / 'images' / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or (target.exists() and target.stat().st_nlink > 1) or output not in target.resolve().parents:
            raise ValueError('Unsafe OCR asset destination')
        target.write_bytes(payload)
        assets[asset_id] = {'asset_id': asset_id, 'path': 'images/' + filename, 'bytes': len(payload)}
    return asset_id


def batch_script(assets: list[dict], languages: str = 'ron+eng+rus') -> str:
    # Every shell argument is quoted even though assets are content-hash filenames.
    lines = ['#!/bin/sh', 'set -u', 'mkdir -p /ocr/text /ocr/errors', 'failures=0']
    for asset in assets:
        asset_id = asset['asset_id']
        source = '/ocr/' + asset['path']
        destination = '/ocr/text/' + asset_id + '.txt'
        error_file = '/ocr/errors/' + asset_id + '.log'
        status_file = '/ocr/errors/' + asset_id + '.status'
        lines.append('if [ -f ' + shlex.quote(destination) + ' ] && [ -f ' + shlex.quote(status_file) + ' ] && read -r previous < ' + shlex.quote(status_file) + ' && [ \"$previous\" = 0 ]; then :; elif tesseract ' + shlex.quote(source) + ' stdout -l ' + shlex.quote(languages) +
                     ' > ' + shlex.quote(destination) + ' 2> ' + shlex.quote(error_file) +
                     '; then printf \'0\\n\' > ' + shlex.quote(status_file) +
                     '; else code=$?; printf \'%s\\n\' \"$code\" > ' + shlex.quote(status_file) +
                     '; failures=$((failures + 1)); fi')
    lines.extend(['printf \'OCR failed assets: %s\\n\' "$failures"', '[ "$failures" -eq 0 ]'])
    return '\n'.join(lines) + '\n'


def plan_ocr(source: Path, catalog: Path, corpus: Path, output: Path) -> dict:
    source, output = validate_directories(source, output)
    corpus = corpus.resolve()
    if output == corpus:
        raise ValueError('OCR output must be a separate subdirectory or sibling of the corpus')
    records = jsonl(catalog)
    statuses = {r['source_id']: r for r in jsonl(corpus / 'source_statuses.jsonl')}
    assets, references, warnings = {}, [], []
    cached_pdf = {}
    previous_path = output / 'plan.json'
    if previous_path.is_file() and not previous_path.is_symlink():
        previous = json.loads(previous_path.read_text(encoding='utf-8'))
        prior_assets = {a['asset_id']: a for a in previous.get('assets', [])}
        for reference in previous.get('references', []):
            if reference.get('kind') == 'pdf_page' and reference.get('source_sha256') and reference.get('asset_id') in prior_assets:
                cached_pdf[(reference['source_id'], reference['page'], reference['source_sha256'])] = prior_assets[reference['asset_id']]
    for record in records:
        extension = record['extension']
        if extension not in {'.docx', '.pdf', '.png', '.jpg', '.jpeg'}:
            continue
        try:
            path = source_path(source, record['path'])
            if sha256(path) != record['sha256']:
                raise ValueError('Source hash changed since catalog')
            status = statuses.get(record['source_id'], {})
            is_private = bool(status.get('protected'))
            if extension == '.docx':
                with zipfile.ZipFile(path) as archive:
                    for member in archive.infolist():
                        if not member.filename.startswith('word/media/') or member.is_dir():
                            continue
                        image_extension = Path(member.filename).suffix.lower()
                        if image_extension not in SUPPORTED_IMAGES:
                            warnings.append({'source_id': record['source_id'], 'path': record['path'],
                                             'part': member.filename, 'code': 'unsupported_embedded_image'})
                            continue
                        if member.file_size > MAX_IMAGE_BYTES:
                            warnings.append({'source_id': record['source_id'], 'part': member.filename,
                                             'code': 'embedded_image_too_large'})
                            continue
                        asset_id = add_asset(output, assets, archive.read(member), image_extension)
                        references.append({'source_id': record['source_id'], 'path': record['path'],
                                           'asset_id': asset_id, 'kind': 'docx_image', 'part': member.filename,
                                           'protected': is_private, 'requires_review': True})
            elif extension == '.pdf':
                artifact = status.get('artifact')
                if not artifact:
                    continue
                extracted_path = corpus / artifact
                if corpus not in extracted_path.resolve().parents:
                    raise ValueError('Extracted PDF artifact escapes corpus')
                extracted = json.loads(extracted_path.read_text(encoding='utf-8'))
                corrupt_pages = {block['page'] for block in extracted.get('blocks', []) if block.get('page') and text_corruption(block.get('text', ''))['corrupt']}
                target_pages = set(extracted.get('low_text_pages', [])) | corrupt_pages | set(extracted.get('corrupted_text_pages', []))
                for page in sorted(target_pages):
                    cached = cached_pdf.get((record['source_id'], page, record['sha256']))
                    cached_path = output / cached['path'] if cached else None
                    if cached_path and cached_path.is_file() and not cached_path.is_symlink() and sha256(cached_path) == cached['asset_id']:
                        payload = cached_path.read_bytes()
                    else:
                        payload = render_pdf_page(path, page)
                    asset_id = add_asset(output, assets, payload, '.png')
                    references.append({'source_id': record['source_id'], 'path': record['path'],
                                       'asset_id': asset_id, 'kind': 'pdf_page', 'page': page, 'source_sha256': record['sha256'],
                                       'replace_corrupt_page': page in corrupt_pages,
                                       'protected': is_private, 'requires_review': True})
            else:
                asset_id = add_asset(output, assets, path.read_bytes(), extension)
                references.append({'source_id': record['source_id'], 'path': record['path'],
                                   'asset_id': asset_id, 'kind': 'standalone_image',
                                   'protected': is_private, 'requires_review': True})
        except Exception as exc:
            warnings.append({'source_id': record['source_id'], 'path': record['path'],
                             'code': 'ocr_planning_error', 'error': str(exc)})
    plan = {'schema_version': 1, 'source': str(source), 'corpus': str(corpus),
            'assets': sorted(assets.values(), key=lambda a: a['asset_id']),
            'references': references, 'warnings': warnings,
            'reference_counts': dict(Counter(r['kind'] for r in references)),
            'approved_for_indexing': False}
    write_json(output, 'plan.json', plan)
    safe_write(output, 'run-ocr.sh', batch_script(plan['assets']))
    safe_write(output, 'README.md', '# OCR local\n\nFișierele din `images/` sunt copii pentru OCR. Originalele nu sunt modificate.\n\n'
               'Rulează scriptul `run-ocr.sh` într-un container cu Tesseract, montând acest folder la `/ocr`. '
               'Planul conține proveniența și separă sursele protejate. `merge` păstrează textele OCR ca propuneri de verificat, fără aprobare sau indexare.\n')
    return {'assets': len(plan['assets']), 'references': len(references),
            'reference_counts': plan['reference_counts'], 'warnings': len(warnings),
            'plan': str(output / 'plan.json')}


def merge_ocr(corpus: Path, output: Path) -> dict:
    corpus, output = corpus.resolve(), output.resolve()
    plan = json.loads((output / 'plan.json').read_text(encoding='utf-8'))
    if Path(plan['corpus']).resolve() != corpus:
        raise ValueError('OCR plan belongs to a different corpus')
    documents = jsonl(corpus / 'documents.jsonl')
    by_id = {d['source_id']: d for d in documents}
    results, successes, empty, missing, failed, protected_count = [], 0, 0, 0, 0, 0
    for reference in plan['references']:
        asset_id = reference['asset_id']
        if not re_hash(asset_id):
            raise ValueError('Invalid OCR asset identifier')
        text_path = output / 'text' / (asset_id + '.txt')
        result = dict(reference)
        status_path = output / 'errors' / (asset_id + '.status')
        if status_path.is_file() and status_path.read_text().strip() != '0':
            result['status'] = 'failed_output'
            failed += 1
            results.append(result)
            continue
        if not text_path.is_file() or text_path.is_symlink():
            result['status'] = 'missing_output'
            missing += 1
            results.append(result)
            continue
        text = text_path.read_text(encoding='utf-8', errors='replace').strip()
        if not text:
            result['status'] = 'empty_output'
            empty += 1
            results.append(result)
            continue
        result['text'] = text
        result['status'] = 'protected_ocr' if reference['protected'] else 'ocr_candidate'
        successes += 1
        if reference['protected']:
            protected_count += 1
        else:
            document = by_id.get(reference['source_id'])
            if document:
                if reference.get('replace_corrupt_page') and not text_corruption(text)['corrupt']:
                    replaced = False
                    for index, block in enumerate(document['blocks']):
                        if block.get('page') == reference.get('page') and text_corruption(block.get('text', ''))['corrupt']:
                            document['blocks'][index] = stable_block(document['source_id'], block.get('ordinal', index), text, type='page_ocr', page=reference['page'], asset_id=asset_id, requires_review=True)
                            replaced = True
                    if replaced:
                        document['content'] = '\n\n'.join(block['text'] for block in document['blocks'])
                        document['metadata']['warnings'].append({'code': 'corrupted_pdf_page_replaced_by_ocr', 'page': reference['page'], 'asset_id': asset_id})
                if normal(text) not in normal(document['content']):
                    label = ('pagina ' + str(reference['page'])) if 'page' in reference else reference.get('part', 'imagine')
                    addendum = 'Text citit automat din ' + label + ' (necesită verificare vizuală):\n' + text
                    block = stable_block(document['source_id'], len(document['blocks']), addendum,
                                         type='ocr_addendum', asset_id=asset_id,
                                         page=reference.get('page'), part=reference.get('part'),
                                         requires_review=True)
                    document['blocks'].append(block)
                    document['content'] = (document['content'] + '\n\n' + addendum).strip()
                    document['candidate_for_indexing'] = True
                    document['approved_for_indexing'] = False
                    document['metadata']['warnings'].append({'code': 'ocr_addendum_requires_review',
                                                             'asset_id': asset_id, 'page': reference.get('page')})
        results.append(result)
    for document in documents:
        corrupt_blocks = [block for block in document['blocks'] if text_corruption(block.get('text', ''))['corrupt']]
        if corrupt_blocks:
            document['metadata']['warnings'].append({'code': 'unresolved_corrupted_blocks_excluded', 'count': len(corrupt_blocks)})
            document['blocks'] = [block for block in document['blocks'] if not text_corruption(block.get('text', ''))['corrupt']]
            document['content'] = '\n\n'.join(block['text'] for block in document['blocks']).strip()
            document['candidate_for_indexing'] = bool(document['content'])
    safe_write(output, 'results.jsonl', ''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in results))
    safe_write(output, 'documents.ocr.jsonl', ''.join(json.dumps(d, ensure_ascii=False) + '\n' for d in documents))
    summary = {'references': len(results), 'recognized_references': successes, 'empty_references': empty,
               'missing_references': missing, 'failed_references': failed, 'protected_references': protected_count,
               'common_documents': len(documents), 'common_candidates': sum(bool(d['candidate_for_indexing']) for d in documents),
               'approved_documents': 0, 'output': str(output / 'documents.ocr.jsonl'),
               'warning': 'OCR text is not a verified interpretation of figures, charts or tables.'}
    write_json(output, 'summary.json', summary)
    return summary


def re_hash(value: str) -> bool:
    return len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['plan', 'merge'])
    parser.add_argument('--source', type=Path, default=Path('data'))
    parser.add_argument('--catalog', type=Path, default=Path('knowledge/work/catalog/manifest.jsonl'))
    parser.add_argument('--corpus', type=Path, default=Path('knowledge/work/corpus'))
    parser.add_argument('--output', type=Path, default=Path('knowledge/work/ocr'))
    args = parser.parse_args()
    try:
        result = plan_ocr(args.source, args.catalog, args.corpus, args.output) if args.command == 'plan' else merge_ocr(args.corpus, args.output)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
