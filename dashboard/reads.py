"""Reads of Notes. A Read is one Agent tool call that opens one Note file. A search hit that does not open the file is not a Read.
The rules come from the research "Which log entries mark a Read of a Note?". All counts are estimates:
a Python script that opens a Note, and a read through a shell variable, are not seen."""
import json
import os
import re
import shlex
import sqlite3
from datetime import datetime

DAYS = 30
SAVE_FLOW = 120  # seconds: a read this close to a write of the same Note is part of the save, not a Read
READ_VERBS = {'cat', 'head', 'tail', 'sed', 'less', 'more', 'nl', 'bat'}
SEARCH_VERBS = {'rg', 'grep', 'egrep', 'awk'}
WRITE_VERBS = {'tee', 'cp', 'mv', 'rm', 'touch'}
RANK = {'write': 4, 'read': 3, 'script': 2, 'search': 1, 'meta': 0}
BASE_RE = re.compile(r'\b(\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.md)\b')
SEP = set(';&|\n')


def strip_heredocs(cmd):
    """Remove heredoc bodies and keep the line that opens the heredoc."""
    out, lines, i = [], cmd.split('\n'), 0
    while i < len(lines):
        out.append(lines[i])
        tags = re.findall(r"<<-?\s*['\"]?([A-Za-z_][A-Za-z0-9_]*)['\"]?", lines[i])
        i += 1
        for tag in tags:
            while i < len(lines) and lines[i].strip() != tag:
                i += 1
            i += 1
    return '\n'.join(out)


def segments(body):
    """Split on ; && || | & and newline outside quotes. Yields word lists. A plain regex split would cut `grep -E "a|b"`."""
    try:
        lex = shlex.shlex(body, posix=True, punctuation_chars=';&|\n')
        lex.whitespace, lex.whitespace_split, lex.commenters = ' \t\r', True, ''
        tokens = list(lex)
    except ValueError:  # unbalanced quotes: fall back to a plain split
        for part in re.split(r'\|\||&&|[;|\n]', body):
            if part.strip():
                yield part.split()
        return
    cur = []
    for t in tokens:
        if t and set(t) <= SEP:
            if cur:
                yield cur
            cur = []
        else:
            cur.append(t)
    if cur:
        yield cur


WRAPPERS = {'timeout', 'sudo', 'command', 'nohup', 'time', 'env', 'nice'}


def verb_of(words):
    """The command a segment runs: skip wrappers such as `timeout 5`, their options and leading VAR=value words."""
    after_timeout = False
    for w in words:
        w = os.path.basename(w)
        if w in WRAPPERS:
            after_timeout = w == 'timeout'
        elif w.startswith('-') or re.match(r'\w+=', w):
            continue
        elif after_timeout and re.fullmatch(r'\d+(\.\d*)?[smhd]?', w):  # the duration of timeout
            after_timeout = False
        else:
            return w
    return ''


def classify_shell(cmd, home, notes):
    """{note: 'write'|'read'|'script'|'search'|'meta'} for one shell command: the strongest kind per Note."""
    h = re.escape(home)
    note_re = re.compile(rf'(?:~|\$HOME|{h})/brain/notes/([A-Za-z0-9._-]+\.md)')
    body = strip_heredocs(cmd)
    has_dir = bool(re.search(rf'(?:~|\$HOME|{h})/brain\b', body))  # a bare name counts only when the command names the Brain
    res = {}
    for words in segments(body):
        seg = ' '.join(words)
        hit = set(note_re.findall(seg)) | (set(BASE_RE.findall(seg)) if has_dir else set())
        hit &= notes
        if not hit:
            continue
        verb = verb_of(words)
        redirect = re.search(r'(?<![0-9&>])>>?(?!&)\s*(\S+)', seg)  # stdout only: `2>/dev/null` and `2>&1` are not writes
        to_note = bool(redirect and (verb == 'cat' or 'brain/notes/' in redirect[1] or BASE_RE.search(redirect[1])))
        if verb == 'sed' and re.search(r'(^|\s)-i', seg) or to_note or verb in WRITE_VERBS:
            kind = 'write'
        elif verb in READ_VERBS:
            kind = 'read'
        elif verb in SEARCH_VERBS:
            kind = 'search'
        elif verb in ('python', 'python3'):
            kind = 'script'
        else:
            kind = 'meta'
        for n in hit:
            if n not in res or RANK[kind] > RANK[res[n]]:
                res[n] = kind
    return res


def note_of_path(p, home, notes, cwd=None):
    if not isinstance(p, str):
        return None
    if p.startswith('~'):
        p = home + p[1:]
    if not p.startswith('/') and cwd:
        p = os.path.join(cwd, p)
    d, b = os.path.split(os.path.normpath(p))
    return b if d == f'{home}/brain/notes' and b in notes else None


def count_reads(events, since):
    """{note: Reads} from (epoch, note, 'read'|'write') events. A read within SAVE_FLOW seconds of a write of the same Note is not counted."""
    writes = {}
    for ts, note, kind in events:
        if kind == 'write':
            writes.setdefault(note, []).append(ts)
    out = {}
    for ts, note, kind in events:
        if kind == 'read' and ts >= since and not any(abs(ts - w) <= SAVE_FLOW for w in writes.get(note, ())):
            out[note] = out.get(note, 0) + 1
    return out


def iter_tool_calls(projects, since):
    """(epoch, tool name, input dict) for each assistant tool call since `since` in the Claude transcripts, sub-agent transcripts too.
    A transcript not changed since then is not read. A tool call that appears twice is yielded once."""
    seen = set()
    for path in [*projects.glob('*/*.jsonl'), *projects.glob('*/*/subagents/*.jsonl')]:
        try:
            if path.stat().st_mtime < since:
                continue
            lines = path.read_text(errors='replace').splitlines()
        except OSError:
            continue
        for line in lines:
            if 'brain' not in line:  # cheap test before the JSON parse
                continue
            try:
                rec = json.loads(line)
                if rec['type'] != 'assistant':
                    continue
                ts = datetime.fromisoformat(rec['timestamp'].replace('Z', '+00:00')).timestamp()
                calls = [(ts, it['name'], it['input'], it['id']) for it in rec['message']['content'] if it['type'] == 'tool_use']
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            for ts, name, inp, call_id in calls:
                if ts >= since and isinstance(inp, dict) and call_id not in seen:
                    seen.add(call_id)
                    yield ts, name, inp


def claude_reads(projects, home, notes, now):
    since = now.timestamp() - DAYS * 86400
    events = []
    for ts, name, inp in iter_tool_calls(projects, since - SAVE_FLOW):
        if name == 'Read':
            n = note_of_path(inp.get('file_path'), home, notes)
            events += [(ts, n, 'read')] if n else []
        elif name in ('Write', 'Edit', 'MultiEdit'):
            n = note_of_path(inp.get('file_path'), home, notes)
            events += [(ts, n, 'write')] if n else []
        elif name == 'Bash':
            events += [(ts, n, k) for n, k in classify_shell(str(inp.get('command', '')), home, notes).items() if k in ('read', 'write')]
    return count_reads(events, since)


def hermes_reads(db, home, notes, now):
    """Reads per Note from the Hermes database. None when it cannot be read."""
    since = now.timestamp() - DAYS * 86400
    try:
        con = sqlite3.connect(f'file:{db}?mode=ro', uri=True, timeout=5)
        try:
            rows = con.execute('SELECT m.timestamp, s.cwd, m.tool_calls FROM messages m LEFT JOIN sessions s ON s.id = m.session_id '
                               "WHERE m.timestamp >= ? AND m.tool_calls LIKE '%brain%'", (since - SAVE_FLOW,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    events = []
    for ts, cwd, calls in rows:
        try:
            for call in json.loads(calls):
                name, args = call['function']['name'], json.loads(call['function'].get('arguments') or '{}')
                if name == 'tool_call':  # a wrapper: the real tool and its arguments are inside
                    name, args = args['name'], args.get('arguments') or {}
                    args = json.loads(args) if isinstance(args, str) else args
                events += _hermes_events(ts, name, args, home, notes, cwd)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # a row in a shape we do not know holds no Read we can count
    return count_reads(events, since)


def _hermes_events(ts, name, args, home, notes, cwd):
    if name in ('read_file', 'write_file', 'patch'):
        n = note_of_path(args.get('path'), home, notes, cwd)
        return [(ts, n, 'read' if name == 'read_file' else 'write')] if n else []
    if name == 'terminal':
        return [(ts, n, k) for n, k in classify_shell(str(args.get('command', '')), home, notes).items() if k in ('read', 'write')]
    if name == 'execute_code':  # a Python string that calls the two tools
        code, out = str(args.get('code', '')), []
        for m in re.finditer(r"""read_file\(\s*(?:path\s*=\s*)?['"]([^'"]+)['"]""", code):
            n = note_of_path(m[1], home, notes, cwd)
            out += [(ts, n, 'read')] if n else []
        for m in re.finditer(r"""terminal\(\s*(?:command\s*=\s*)?(['"])(.*?)\1\s*[,)]""", code, re.S):
            out += [(ts, n, k) for n, k in classify_shell(m[2], home, notes).items() if k in ('read', 'write')]
        return out
    return []
