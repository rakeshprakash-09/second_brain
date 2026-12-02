#!/usr/bin/env python3
"""Read-only probe of the Master copy. It runs on WSL, started over SSH by the Dashboard, and prints one JSON object.
It keeps no cache and writes nothing. shortcut: no cache, add one when the probe takes more than 5 s (today 1.1 s)."""
import json
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

import reads

BRAIN = Path(os.environ.get('BRAIN_DIR', '~/brain')).expanduser()
CLAUDE_PROJECTS = Path(os.environ.get('CLAUDE_PROJECTS', '~/.claude/projects')).expanduser()
DAYS = 30
# A path of the Brain: ~/brain, $HOME/brain, /home/<user>/brain, or a bare brain/ after a space or quote. Not second_brain or second-brain.
BRAIN_PATH = re.compile(r'(?:(?:~|\$HOME|\$\{HOME\}|/home/[\w.-]+)|(?<=[\s"\'=]))/?brain(?:/|[\s"\']|$)')
SEARCH = re.compile(r'\b(?:rg|grep|find)\b')
MOVED = re.compile(r'-(claude|hermes)-.*\.md$')  # the only files the sync moves, besides the Rules file


def list_files(brain):
    """{'notes/x.md': [size, mtime]} for the files the sync moves. The Dashboard compares two such lists to find Drift."""
    out = {}
    for path in [brain / 'AGENTS.md', *(f for d in ('notes', 'sessions') for f in (brain / d).glob('*.md') if MOVED.search(f.name))]:
        try:
            st = path.stat()
        except OSError:
            continue  # a file that vanished while we list is not Drift
        out[str(path.relative_to(brain))] = [st.st_size, int(st.st_mtime)]
    return out


def note_names(brain):
    return {p.name for p in (brain / 'notes').glob('*.md')}


def _tail(path, size=200_000):
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - size))
            return f.read().decode(errors='replace').splitlines()
    except OSError:
        return []


def sync_exits(path, now, days=8):
    """The `exit <code>` lines of the Master sync log, as {'at': iso time, 'exit': code}."""
    out = []
    for line in _tail(path):
        stamp, _, msg = line.partition(' ')
        try:
            at = datetime.fromisoformat(stamp)
            if msg.startswith('exit ') and at >= now - timedelta(days=days):
                out.append({'at': stamp, 'exit': int(msg[5:])})
        except ValueError:
            continue
    return out


def ingest_last(path):
    """The time of the newest `ingest done` line of the Master Ingest log, or None."""
    for line in reversed(_tail(path)):
        stamp, _, msg = line.partition(' ')
        if msg.startswith('ingest done'):
            return stamp
    return None


def claude_searches(projects, now):
    """Brain searches per local day, last 30 days: a Bash call whose command names the Brain and runs rg, grep or find.
    An estimate: a search after a cd is missed."""
    first = datetime.combine((now - timedelta(days=DAYS - 1)).date(), datetime.min.time(), tzinfo=now.tzinfo)
    out = {}
    for ts, name, inp in reads.iter_tool_calls(projects, first.timestamp()):
        cmd = str(inp.get('command', '')) if name == 'Bash' else ''
        if BRAIN_PATH.search(cmd) and SEARCH.search(cmd):
            day = datetime.fromtimestamp(ts, now.tzinfo).date().isoformat()
            out[day] = out.get(day, 0) + 1
    return out


def probe(brain=BRAIN, now=None, projects=CLAUDE_PROJECTS):
    now = now or datetime.now().astimezone()
    return {'probed_at': now.isoformat(timespec='seconds'), 'wsl_sync_runs': sync_exits(brain / 'sync.log', now),
            'ingest_last': ingest_last(brain / 'ingest.log'), 'files': list_files(brain),
            'claude': {'searches': claude_searches(projects, now),
                       'reads': reads.claude_reads(projects, str(Path.home()), note_names(brain), now)}}


if __name__ == '__main__':
    print(json.dumps(probe()))
