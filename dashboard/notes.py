"""Notes for the page: the recent list and a single Note to read. Read-only. A Note is a file in notes/ named YYYY-MM-DD-agent-slug.md."""
import re

NAME = re.compile(r'^(\d{4}-\d{2}-\d{2})-(claude|hermes)-([\w.-]+)\.md$')
MAX_BYTES = 200_000


def parse_topics(text):
    """The `topics:` of a Note's frontmatter: a comma string, a bracket list `[a, b]`, or a YAML list on the lines below.
    Lower case, trimmed, spaces inside a topic kept, no merge of near-duplicates. Text with no `topics:` gives []."""
    if not text.startswith('---\n'):
        return []
    head = text[4:].partition('\n---')[0].splitlines()
    for i, line in enumerate(head):
        if not line.startswith('topics:'):
            continue
        value = line[len('topics:'):].strip()
        if value:
            items = value.replace('[', '').replace(']', '').split(',')
        else:
            items = []
            for below in head[i + 1:]:
                m = re.match(r'\s*-\s+(.*)', below)
                if not m:
                    break
                items.append(m[1])
        return [t for t in (x.strip().strip('\'"').strip().lower() for x in items) if t]
    return []


def title(slug):
    """The Note's name: its slug as a sentence. The file name is the only title a Note has."""
    text = slug.replace('-', ' ')
    return text[:1].upper() + text[1:]


def entry(name):
    m = NAME.match(name)
    return {'name': name, 'title': title(m[3]), 'agent': m[2], 'date': m[1]}


def _mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return 0  # the sync deleted it while we sorted


def listing(brain, with_topics=False):
    """All Notes as entries, newest first: by the date in the name, then by file time. With topics, each entry also holds its topic list."""
    files = [p for p in (brain / 'notes').glob('*.md') if NAME.match(p.name)]
    files.sort(key=lambda p: (p.name[:10], _mtime(p)), reverse=True)
    return [{**entry(p.name), **({'topics': _topics(p)} if with_topics else {})} for p in files]


def _topics(path):
    try:
        with open(path, 'rb') as f:
            return parse_topics(f.read(4096).decode(errors='replace'))
    except OSError:
        return []


def view(entries, reads, claude_reads, limit=5):
    """The Notes part of the overview. entries: newest first. reads: {name: Reads in 30 days}.
    claude_reads: {'known', 'offline', 'as_of'}, so the page can say when the Claude Reads are missing or old."""
    counted = [{**e, 'reads': reads.get(e['name'], 0)} for e in entries]
    most = sorted((n for n in counted if n['reads']), key=lambda n: -n['reads'])  # a stable sort: equal Reads stay newest first
    return {'count': len(counted), 'recent': counted[:limit], 'most_read': most[:limit], 'zero': [n for n in counted if not n['reads']],
            'claude_reads': claude_reads}


def read(brain, name):
    """One Note as {name, title, agent, date, topics, body}, or None. Only an existing file in notes/ with a Note name is read."""
    if not NAME.match(name):
        return None
    path = (brain / 'notes' / name).resolve()
    if path.parent != (brain / 'notes').resolve() or not path.is_file():  # a symlink out of notes/ is not a Note
        return None
    try:
        text = path.read_bytes()[:MAX_BYTES].decode(errors='replace')
    except OSError:
        return None
    meta = {}
    if text.startswith('---\n'):
        head, sep, rest = text[4:].partition('\n---')
        if sep:
            meta = dict(line.split(':', 1) for line in head.splitlines() if ':' in line)
            text = rest
    return {**entry(name), 'topics': meta.get('topics', '').strip(), 'body': text.lstrip('\n')}
