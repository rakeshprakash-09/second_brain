#!/usr/bin/env python3
"""Agent Brain Dashboard: a read-only web view of the Brain's health. It runs on the Master copy (ADR 0005), reads Homebot over SSH and writes nothing.
It also serves the Quartz graph site (built by `bin/brain-site`) on a second port."""
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
from datetime import datetime
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import agents
import fixtures
import ingest
import master
import notes
import probe
import reads
import sync_log

HERE = Path(__file__).resolve().parent
STATIC = HERE / 'static'
BRAIN = Path(os.environ.get('BRAIN_DIR', '~/brain')).expanduser()
SITE = Path(os.environ.get('SITE_DIR', '~/.cache/brain-quartz/site')).expanduser()
FIXTURES = os.environ.get('DASHBOARD_FIXTURES') == '1'
CACHE_SECONDS = 60
# The Master copy is this machine: its probe runs here. Homebot answers one probe over SSH (`replica_probe.py` in its copy of the Dashboard).
MASTER = master.Master([sys.executable, str(HERE / 'probe.py')], timeout=20, ttl=300)
REPLICA = master.Master(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5', 'homebot', 'python3 ~/agent-brain-dashboard/replica_probe.py'], timeout=30, ttl=90)
CSP = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:"
mimetypes.add_type('font/woff2', '.woff2')


def summarise(checks):
    """The title row: the worst state as a label, and one sentence with the worst problem and its next step."""
    bad = [c for c in checks if c['state'] in ('warn', 'fail')]
    failing = [c for c in bad if c['state'] == 'fail']
    if not bad:
        last = next(c for c in checks if c['name'] == 'Last sync')
        return {'tone': 'ok', 'label': 'Healthy', 'finding': f"All checks pass. The last sync ran {last['value']}."}
    lead = sorted(bad, key=lambda c: (c['state'] != 'fail', c['rank']))[0]
    more = f" {len(bad) - 1} more {'checks' if len(bad) > 2 else 'check'} below." if len(bad) > 1 else ''
    return {'tone': 'fail' if failing else 'warn',
            'label': f'{len(failing)} failing' if failing else f'{len(bad)} to check',
            'finding': f"{lead['finding']} {lead['hint']}{more}"}


def overview(now, log_lines, ingest_job, m, replica_files, agent_use, notes_view, r=None):
    """m is the answer of the Master probe (this machine), r the answer of the Homebot probe. Without r, m stands for both.
    A failed probe makes the checks that need its data show "off"."""
    r = r or m
    runs = master.with_wsl_failures(sync_log.parse_runs(log_lines), (m['last_good'] or {}).get('wsl_sync_runs', []))
    last_ok = next((r_['done'] for r_ in reversed(runs) if r_['result'] == 'ok'), None)
    blind = not r['ok'] and not log_lines  # Homebot never answered: no log, no job, no file list
    off = master.off
    checks = [off('Last sync') if blind else sync_log.check_last_sync(runs, now, m['ok']),
              off('Last Ingest, Homebot') if blind else ingest.check_ingest_homebot(ingest_job, now),
              master.check_ingest_master(m, now),
              off('Failures, 7 days') if blind else sync_log.check_failures(runs, now, (ingest_job or {}).get('last_status') == 'ok'),
              master.check_drift(m, None if blind else replica_files, last_ok, now),
              master.check_reachable(r, last_ok, now)]
    return {'updated': now.isoformat(timespec='seconds'), 'summary': summarise(checks), 'checks': checks,
            'strip': sync_log.strip(runs, now), 'agents': agent_use, 'notes': notes_view, 'fixtures': FIXTURES}


def read_counts(m, names, now, hermes=None):
    """Reads per Note in 30 days, Hermes and Claude together, and what the page needs to say about the Claude part.
    hermes is {Note: Reads} from the Homebot probe, or None. A failed Master probe shows the last good Claude result, with its age."""
    good = m['data'] if m['ok'] else m['last_good']
    claude = ((good or {}).get('claude') or {}).get('reads')
    counts = {n: (hermes or {}).get(n, 0) + (claude or {}).get(n, 0) for n in names}
    return counts, {'known': claude is not None, 'offline': not m['ok'],
                    'as_of': m['last_good_at'].isoformat(timespec='seconds') if not m['ok'] and claude is not None else None}


_cache = {}


def current_overview(scenario_name=None):
    """Keep each result in memory for CACHE_SECONDS. A scenario name works only in fixture mode."""
    key = scenario_name if FIXTURES and scenario_name in fixtures.SCENARIOS else ('mixed' if FIXTURES else None)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    now = datetime.now().astimezone()
    r = None
    if key:
        lines, job, m, replica, use, recent = fixtures.scenario(key, now)
    else:
        m, r = MASTER.get(), REPLICA.get()
        rd = (r['data'] if r['ok'] else r['last_good']) or {}  # a failed probe shows the last good answer
        lines, job, replica = rd.get('sync_log', []), rd.get('job'), rd.get('files') or {}
        series = agents.daily(BRAIN, now.date())
        series['hermes']['searches'] = rd.get('hermes_searches')
        good = m['data'] if m['ok'] else m['last_good']  # a failed probe shows the last good result, with its age
        series['claude']['searches'] = agents.claude_searches(((good or {}).get('claude') or {}).get('searches'), now.date())
        use = agents.view(now.date(), series, claude_offline=not m['ok'],
                          claude_as_of=m['last_good_at'].isoformat(timespec='seconds') if not m['ok'] and good else None)
        entries = notes.listing(BRAIN)
        recent = notes.view(entries, *read_counts(m, {e['name'] for e in entries}, now, rd.get('hermes_reads')))
    data = overview(now, lines, job, m, replica, use, recent, r)
    _cache[key] = (time.monotonic(), data)
    return data


class Handler(BaseHTTPRequestHandler):
    def send(self, status, body, ctype):
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Content-Security-Policy', CSP)
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def do_GET(self):
        path, _, query = self.path.partition('?')
        args = parse_qs(query)
        if path == '/api/overview':
            return self.send(200, json.dumps(current_overview((args.get('scenario') or [None])[0])).encode(), 'application/json')
        if path == '/favicon.ico':  # the page has no icon; an empty answer keeps the browser console clean
            return self.send(204, b'', 'image/x-icon')
        if path == '/api/note':
            name = (args.get('name') or [''])[0]
            note = fixtures.note(name) if FIXTURES else notes.read(BRAIN, name)
            return self.send(200, json.dumps(note).encode(), 'application/json') if note else self.send(404, b'Not found', 'text/plain')
        rel = 'index.html' if path == '/' else path.removeprefix('/static/') if path.startswith('/static/') else None
        target = (STATIC / rel).resolve() if rel else None
        if target and target.is_file() and STATIC in target.parents:  # a path outside static/ is a 404, never a read
            ctype = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
            return self.send(200, target.read_bytes(), ctype + ('; charset=utf-8' if ctype.startswith('text/') or ctype.endswith(('javascript', 'json')) else ''))
        self.send(404, b'Not found', 'text/plain')

    do_HEAD = do_GET


def bind_addresses():
    """The Tailscale IP of this machine and 127.0.0.1 (Windows reaches WSL there). DASHBOARD_BIND replaces both, for tests. It never binds to all interfaces."""
    ip = os.environ.get('DASHBOARD_BIND')
    if not ip:
        try:
            ip = subprocess.run(['tailscale', 'ip', '-4'], capture_output=True, text=True, timeout=10, check=True).stdout.split()[0]
        except (OSError, subprocess.SubprocessError, IndexError):
            sys.exit('No Tailscale IP. The Dashboard does not start without it.')
    if ip in ('0.0.0.0', '::'):
        sys.exit('The Dashboard never binds to all interfaces.')
    return [ip] if os.environ.get('DASHBOARD_BIND') else [ip, '127.0.0.1']


class Site(SimpleHTTPRequestHandler):
    """The Quartz site: static files with clean URLs (`/note` serves `note.html`). SimpleHTTPRequestHandler refuses paths outside its directory."""

    def translate_path(self, path):
        full = super().translate_path(path)
        return full + '.html' if not os.path.exists(full) and os.path.exists(full + '.html') else full

    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache')  # a rebuild changes every file: the browser must ask again, never use an old copy unasked
        super().end_headers()

    def log_message(self, *args):
        pass


def serve(handler, port):
    for ip in bind_addresses():
        threading.Thread(target=ThreadingHTTPServer((ip, port), handler).serve_forever, daemon=True).start()


if __name__ == '__main__':
    serve(Handler, int(os.environ.get('PORT', 8788)))
    serve(partial(Site, directory=str(SITE)), int(os.environ.get('SITE_PORT', 8789)))
    threading.Event().wait()
