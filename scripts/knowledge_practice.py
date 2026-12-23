#!/usr/bin/env python3
"""Turn the reviewed practice guides (Markdown) into documents for a release.

The guides distil how the academy's mentors answer, without names or personal
figures. Format: `# [module] Title` starts a document, `## Situation` a passage.
Until the academy approves them, build them into a candidate release only.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

HEADER = re.compile(r'^# \[(\d+)\] (.+)$')
# Content the assistant must never learn, whatever the source said.
FORBIDDEN = re.compile(r'la negru|în plic|in plic|https?://|\b07\d{8}\b|\S+@\S+\.\w+', re.I)


def digest(*parts):
    return hashlib.sha256('\n'.join(parts).encode()).hexdigest()


def parse(text, approved=False):
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    found = FORBIDDEN.search(text)
    if found:
        raise ValueError(f'Forbidden content in practice guide: {found.group(0)!r}')
    documents, current, section = [], None, None
    for line in text.splitlines():
        header = HEADER.match(line)
        if header:
            current = {'module_id': int(header.group(1)), 'title': header.group(2).strip(), 'sections': []}
            documents.append(current)
            section = None
        elif line.startswith('## '):
            if current is None:
                raise ValueError('A passage must follow a "# [module] Title" line')
            section = [line[3:].strip(), []]
            current['sections'].append(section)
        elif line.strip():
            if section is None:
                raise ValueError(f'Text outside a passage: {line[:60]!r}')
            section[1].append(line.strip())
    result = []
    for document in documents:
        source_id = 'practice:' + digest(document['title'])[:32]
        blocks = []
        for heading, lines in document['sections']:
            if not lines:
                raise ValueError(f'Empty passage: {heading!r}')
            for kind, value in (('heading', heading), ('paragraph', '\n'.join(lines))):
                blocks.append({'block_id': digest(source_id, kind, heading, value), 'type': kind, 'text': value})
        if not blocks:
            raise ValueError(f'Document without passages: {document["title"]!r}')
        content = '\n\n'.join(b['text'] for b in blocks)
        result.append({
            'source_id': source_id, 'path': f'practice/{source_id[9:]}.md', 'sha256': digest(content),
            'title': document['title'], 'module_id': document['module_id'], 'lesson_id': None,
            'category': 'Ghiduri practice', 'role': 'validated_qa', 'content': content, 'blocks': blocks,
            'approved_for_indexing': True, 'candidate_for_indexing': True,
            'metadata': {'role': 'practice_guide', 'mentor_approval': 'approved' if approved else 'pending'},
        })
    if not result:
        raise ValueError('No practice guides found')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, default=Path('knowledge/work/mentor/practice.md'))
    p.add_argument('--output', type=Path, default=Path('knowledge/work/mentor/documents.jsonl'))
    p.add_argument('--approved', action='store_true', help='The academy has approved this exact text')
    a = p.parse_args()
    try:
        documents = parse(a.input.read_text(), a.approved)
    except (OSError, ValueError) as error:
        print(f'Practice guides failed: {error}', file=sys.stderr)
        return 1
    a.output.write_text(''.join(json.dumps(d, ensure_ascii=False) + '\n' for d in documents))
    print(f"{len(documents)} guides, {sum(len(d['blocks']) // 2 for d in documents)} passages")
    return 0


if __name__ == '__main__':
    sys.exit(main())
