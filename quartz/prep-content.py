#!/usr/bin/env python3
"""Copy ~/brain/notes into a content folder for Quartz (argument 1; default: content/ next to this file). Reads the Brain, never writes to it.
Each copy gets `title` (from the file name) and `tags` (from `topics:`). The original files stay as they are."""
import re, shutil, sys
from pathlib import Path

SRC = Path.home() / 'brain' / 'notes'
DST = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name('content')
shutil.rmtree(DST, ignore_errors=True)
DST.mkdir()
n = 0
for f in sorted(SRC.glob('*.md')):
    text = f.read_text(errors='replace')
    head, body = (text[4:].split('\n---', 1) + [''])[:2] if text.startswith('---\n') else ('', text)
    topics = re.search(r'(?m)^topics:(.*)$', head)
    tags = [t.strip().strip('[]\'"').strip().lower().replace(' ', '-') for t in (topics[1] if topics else '').split(',')]
    title = re.sub(r'^\d{4}-\d{2}-\d{2}-(claude|hermes)-', '', f.stem).replace('-', ' ').capitalize()
    lines = [l for l in head.splitlines() if not l.startswith(('topics:', 'title:', 'tags:'))]
    lines += [f'title: "{title}"', 'tags:'] + [f'  - {t}' for t in tags if t]
    (DST / f.name).write_text('---\n' + '\n'.join(lines) + '\n---' + body)
    n += 1
(DST / 'index.md').write_text('---\ntitle: Agent Brain\n---\nClick a topic in the list to zoom to it. Click a dot in the graph to open a Note below it. Big green dots are topics, small dark dots are Notes.\n')
print(f'{n} notes copied', file=sys.stderr)
