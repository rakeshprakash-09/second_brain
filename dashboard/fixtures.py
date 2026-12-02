"""Fixture mode (DASHBOARD_FIXTURES=1): four scenarios written as sync log lines, an Ingest job and a probe answer, so the real code reads them."""
import datetime
import os
import random
import re
from datetime import timedelta

import agents
import notes

SCENARIOS = ('mixed', 'ok', 'offline', 'failed')
SLEEPS = [(1, 4, 27), (3, 2, 30), (4, 80, 96), (5, 0, 26)]  # (days ago, from slot, to slot): the laptop slept


def scenario(name, now):
    """Return (sync log lines, Ingest job, probe answer, Replica files, Agent use, Notes) for 7 days of 15-minute runs that end at the 15-minute slot before now."""
    top = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    slots = [top - timedelta(minutes=15 * i) for i in range(7 * 96)][::-1]
    asleep = set()
    for ago, a, b in SLEEPS:
        day = (top - timedelta(days=ago)).replace(hour=0, minute=0)
        asleep.update(day + timedelta(minutes=15 * s) for s in range(a, b))
    if name == 'offline':
        asleep.update(s for s in slots if s > top - timedelta(hours=6))
    failed = set(slots[-4:]) if name == 'failed' else {slots[-300]} if name == 'mixed' else set()
    lines = []
    for s in slots:
        if s in asleep:
            continue
        end = s + timedelta(seconds=5)
        lines += [f'{s.isoformat()} start',
                  f'{end.isoformat()} ' + ('sync FAILED' if s in failed else f'sync ok {end.isoformat()} (0 deleted)')]
    ran = now - (timedelta(hours=4, minutes=56) if name == 'failed' else timedelta(hours=1, minutes=12))
    job = {'name': 'brain-ingest', 'last_run_at': ran.isoformat(), 'last_status': 'ok'}
    old = int(now.timestamp()) - 86400
    replica = {f'notes/2026-10-{d}-claude-x.md': [100 + d, old] for d in range(20, 25)}
    master = {k: list(v) for k, v in replica.items()}
    if name == 'mixed':  # 3 files differ: one is missing on the Master copy, one is missing on the Replica, one has another size
        del master['notes/2026-10-20-claude-x.md']
        master['notes/2026-10-27-claude-z.md'] = [80, old]
        master['notes/2026-10-21-claude-x.md'][0] += 1
    data = {'files': master, 'wsl_sync_runs': [], 'ingest_last': (now - timedelta(minutes=9)).isoformat()}
    probe = {'ok': name != 'offline', 'elapsed': 0.4, 'data': data if name != 'offline' else None, 'last_good': None, 'last_good_at': None}
    return lines, job, probe, replica, agent_use(name, now), notes_view(now, name)


def agent_use(name, now):
    r = random.Random(11)  # the same numbers as the approved prototype
    c, h = {'saved': [], 'sessions': [], 'searches': []}, {'saved': [], 'sessions': [], 'searches': []}
    for _ in range(agents.DAYS):
        c['sessions'].append(2 + int(r.random() * 6)); c['searches'].append(int(r.random() * 11)); c['saved'].append(int(r.random() < 0.4))
        h['sessions'].append(10 + int(r.random() * 13)); h['searches'].append(int(r.random() * 5)); h['saved'].append(int(r.random() < 0.25))
    if name == 'mixed':
        h['saved'][-7:] = [0] * 7  # Hermes saved nothing this week: its Warn
    else:
        h['saved'][-4] = 1
    if name == 'offline':
        c['searches'] = None  # Claude searches are read from the Master copy
    return agents.view(now.date(), {'claude': c, 'hermes': h}, claude_offline=name == 'offline')


# shortcut: fake titles on purpose, the real Note titles are personal data. (title, agent, day, Reads in 30 days), as in the approved prototype.
NOTES = [('Restic backup retention on B2', 'claude', 16, 6), ('Caddy reverse proxy for Homebot apps', 'hermes', 16, 4), ('Python venv breaks after Debian upgrade', 'claude', 17, 0),
         ('Git commit signing in WSL', 'claude', 18, 3), ('Telegram bot rate limits', 'hermes', 19, 0), ('Cron PATH does not include bin', 'claude', 20, 2),
         ('SQLite WAL on a network share', 'claude', 21, 0), ('Node 22 fetch and self-signed certs', 'hermes', 22, 2), ('Docker log rotation defaults', 'claude', 23, 1),
         ('Pi-hole upstream DNS over TLS', 'hermes', 23, 0), ('Systemd user service needs linger', 'claude', 24, 1), ('Rsync exclude rules for the vault', 'claude', 25, 0),
         ('Jellyfin hardware transcoding on the N100', 'hermes', 26, 0), ('Postgres dump before a major upgrade', 'claude', 26, 1), ('Fail2ban jail for the SSH port', 'hermes', 27, 0),
         ('Restore a single file from Restic', 'claude', 28, 0)]


def _slug(title):
    return re.sub('[^a-z0-9]+', '-', title.lower()).strip('-')


def _fixture_notes():
    """The fixture Notes, newest first, with Reads and topics."""
    rows = sorted(enumerate(NOTES), key=lambda r: (r[1][2], r[0]), reverse=True)
    return [{**notes.entry(f'2026-10-{d}-{a}-{_slug(t)}.md'), 'reads': r, 'topics': TOPICS[i]} for i, (t, a, d, r) in rows]


def _entries():
    full = _fixture_notes()
    return [{k: n[k] for k in ('name', 'title', 'agent', 'date')} for n in full], {n['name']: n['reads'] for n in full}


def notes_view(now, name='ok'):
    entries, reads = _entries()
    state = {'known': name != 'offline', 'offline': name == 'offline', 'as_of': None}
    return notes.view(entries, reads if state['known'] else {k: v for k, v in reads.items() if '-hermes-' in k}, state)


def note(name):
    """A fixture Note to read, for the names the fixture Notes view lists."""
    for e in _entries()[0]:
        if e['name'] == name:
            return {**e, 'topics': 'backup, restic', 'body': '## Summary\nA fixture Note. The real Dashboard shows the **Note** here, with `code`, lists and [links](https://example.com).\n\n## Atoms\n- First atom\n- Second atom\n\n```\nrestic forget --keep-daily 7\n```\n'}


# Topics of the approved prototype, one list per Note in NOTES.
TOPICS = [['backup', 'restic', 'b2'], ['homebot', 'caddy', 'tls'], ['python', 'debian'], ['wsl', 'git', 'gpg'], ['hermes', 'telegram'],
          ['cron', 'homebot', 'shell'], ['sqlite', 'nas'], ['node', 'tls'], ['docker', 'homebot', 'logs'], ['homebot', 'dns', 'tls'],
          ['systemd', 'homebot', 'hermes'], ['rsync', 'brain', 'backup'], ['homebot', 'docker', 'jellyfin'], ['postgres', 'backup', 'debian'],
          ['ssh', 'homebot', 'security'], ['backup', 'restic']]
