"""A machine probe kept in memory (the Master copy runs here, Homebot answers over SSH), and the checks that read it."""
import json
import subprocess
import threading
import time
from datetime import datetime, timedelta

from sync_log import ago

HINT_RUN = 'Run `~/bin/brain-sync`.'
WSL_RUN_GAP = 600  # seconds: a Homebot run this close before a WSL `exit` line is the run that exit belongs to


class Master:
    """Run the probe at most once per `ttl` seconds, a failed probe too, so a sleeping laptop costs one time-out in 5 min.
    The last good result stays, with its time, so the Agent columns can show it with its age."""

    def __init__(self, cmd, timeout=20, ttl=300):
        self.cmd, self.timeout, self.ttl = cmd, timeout, ttl
        self.lock = threading.Lock()
        self.result = self.ran = self.good = self.good_at = None

    def get(self):
        with self.lock:
            if self.result is None or time.monotonic() - self.ran >= self.ttl:
                self.result, self.ran = self._run(), time.monotonic()
                if self.result['ok']:
                    self.good, self.good_at = self.result['data'], datetime.now().astimezone()
            return {**self.result, 'last_good': self.good, 'last_good_at': self.good_at}

    def _run(self):
        start, data = time.monotonic(), None
        try:
            p = subprocess.run(self.cmd, capture_output=True, text=True, timeout=self.timeout)
            data = json.loads(p.stdout) if p.returncode == 0 else None
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        if not isinstance(data, dict) or 'files' not in data:
            data = None
        return {'ok': data is not None, 'elapsed': time.monotonic() - start, 'data': data}


def with_wsl_failures(runs, wsl_runs):
    """Add a failed run for each WSL `exit` that is not 0 and has no Homebot run before it: the SSH call to Homebot failed."""
    out = list(runs)
    for w in wsl_runs:
        at = datetime.fromisoformat(w['at'])
        if w['exit'] != 0 and not any(0 <= (at - r['at']).total_seconds() <= WSL_RUN_GAP for r in runs):
            out.append({'at': at, 'done': at, 'result': 'fail'})
    return sorted(out, key=lambda r: r['at'])


def off(name):
    return {'name': name, 'state': 'off', 'value': None}


def check_ingest_master(m, now):
    name = 'Last Ingest, Master copy'
    if not m['ok']:
        return off(name)
    stamp = m['data'].get('ingest_last')
    if not stamp:
        return {'name': name, 'rank': 6, 'state': 'warn', 'value': 'No run', 'finding': 'The Master Ingest log holds no run.', 'hint': 'Check the WSL crontab.'}
    age = now - datetime.fromisoformat(stamp)
    if age < timedelta(minutes=30):
        return {'name': name, 'state': 'ok', 'value': ago(age)}
    return {'name': name, 'rank': 6, 'state': 'warn', 'value': ago(age),
            'finding': f'The Master Ingest has not run for {ago(age).removesuffix(" ago")}.', 'hint': 'Check the WSL crontab.'}


def check_drift(m, replica_files, last_ok, now):
    """Files that differ in size, or exist on one side only, and are older than the last `sync ok`. Newer files may be in transit."""
    if not m['ok'] or replica_files is None:
        return off('Drift')
    master_files = m['data']['files']
    drift = 0
    for key in master_files.keys() | replica_files.keys():
        a, b = master_files.get(key), replica_files.get(key)
        if (a is None or b is None or a[0] != b[0]) and last_ok and max(x[1] for x in (a, b) if x) < last_ok.timestamp():
            drift += 1
    if not drift:
        return {'name': 'Drift', 'state': 'ok', 'value': '0 files'}
    return {'name': 'Drift', 'rank': 2, 'state': 'warn', 'value': f'{drift} file{"s" * (drift > 1)}',
            'finding': f'{drift} file{"s differ" if drift > 1 else " differs"} between the Master copy and the Replica.', 'hint': HINT_RUN}


def check_reachable(r, last_ok, now):
    """Homebot reachable: r is the answer of the Homebot probe. The time since the last answer is the time since the newest `sync ok`, so a restart of the server loses nothing."""
    name = 'Homebot reachable'
    if r['ok']:
        return {'name': name, 'state': 'ok', 'value': f'{r["elapsed"]:.1f} s'}
    silent = now - last_ok if last_ok else timedelta.max
    hint = 'Run `tailscale status` and `ssh homebot`.'
    if silent < timedelta(hours=24):
        return {'name': name, 'rank': 4, 'state': 'warn', 'value': 'No answer', 'finding': 'Homebot does not answer.', 'hint': hint}
    since = f' for {ago(silent).removesuffix(" ago")}' if last_ok else ''
    return {'name': name, 'rank': 4, 'state': 'fail', 'value': 'No answer', 'finding': f'Homebot has not answered{since}.', 'hint': hint}
