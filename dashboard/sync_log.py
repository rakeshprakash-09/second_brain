"""Parse the Homebot sync log and judge the Last sync check. Pure functions: the time is passed in."""
from datetime import datetime, time, timedelta

HINT_RUN = 'Run `~/bin/brain-sync` and read its log.'
WARN_AFTER = timedelta(hours=2.5)


def parse_runs(lines):
    """Runs, oldest first: {'at': start, 'done': end, 'result': 'ok'|'fail'|'none'}.
    'none' is a run that did not happen: the Master copy was offline, or a sync was already running.
    A run with no end line (still running, or killed) and a dry run are left out."""
    runs, start = [], None
    for raw in lines:
        stamp, _, msg = raw.rstrip('\n').partition(' ')
        try:
            at = datetime.fromisoformat(stamp)
        except ValueError:
            continue  # rsync file lines carry a stamp too, but a log line without one is not ours
        if msg == 'start':
            start = at
        elif msg.startswith('start'):  # "start (dry run)"
            start = None
        elif start is None:
            continue
        else:
            result = (
                'ok' if msg.startswith('sync ok') else
                'fail' if msg.startswith(('sync FAILED', 'ABORT')) else
                'none' if msg in ('master offline, skipping', 'sync already running') else None)
            if result:
                runs.append({'at': start, 'done': at, 'result': result})
                start = None
    return runs


def ago(delta):
    m = round(delta.total_seconds() / 60)
    return f'{m} min ago' if m < 60 else f'{m // 60} h {m % 60} min ago'


def check_last_sync(runs, now, master_online=None):
    """The Last sync check. master_online None means unknown and counts as online (Fail, not Warn).
    shortcut: unknown means online. The caller passes the WSL probe answer when it has one."""
    done = [r for r in runs if r['result'] != 'none']
    oks = [r for r in done if r['result'] == 'ok']
    if not done:
        return {'name': 'Last sync', 'rank': 1, 'state': 'fail', 'value': 'No run',
                'finding': 'The sync log holds no finished run.', 'hint': HINT_RUN}
    last = done[-1]
    if last['result'] == 'fail':
        clock = last['done'].strftime('%H:%M')
        return {'name': 'Last sync', 'rank': 1, 'state': 'fail', 'value': f'Failed {clock}',
                'finding': f'The last sync failed at {clock}.', 'hint': HINT_RUN}
    age = now - oks[-1]['done']
    if age < WARN_AFTER:
        return {'name': 'Last sync', 'state': 'ok', 'value': ago(age)}
    gap = ago(age).removesuffix(' ago')
    if master_online is False:
        return {'name': 'Last sync', 'rank': 1, 'state': 'warn', 'value': ago(age),
                'finding': f'The Master copy is offline. Nothing has synced for {gap}.',
                'hint': 'Start WSL. Sync starts in 15 min or less.'}
    return {'name': 'Last sync', 'rank': 1, 'state': 'fail', 'value': ago(age),
            'finding': f'Nothing has synced for {gap}.', 'hint': HINT_RUN}


def window_start(now):
    """Midnight of the day 6 days ago: the 7 calendar days of the strip and of the Failures check."""
    return datetime.combine(now.date() - timedelta(days=6), time(), tzinfo=now.tzinfo)


def strip(runs, now):
    """7 rows (oldest first, today last) of 96 cells, one per 15-minute slot: 'ok', 'fail', 'none' (no run) or None (not yet).
    A slot can hold two runs (WSL cron and the Hermes job at minute 30). The worst result wins: fail, ok, none."""
    first = window_start(now).date()
    rows = [['none' if (first + timedelta(days=d), s) <= (now.date(), (now.hour * 60 + now.minute) // 15) else None
             for s in range(96)] for d in range(7)]
    rank = {'none': 0, 'ok': 1, 'fail': 2}
    for r in runs:
        at = r['at'].astimezone(now.tzinfo)
        d = (at.date() - first).days
        slot = (at.hour * 60 + at.minute) // 15
        if 0 <= d < 7 and rows[d][slot] is not None and rank[r['result']] > rank[rows[d][slot]]:
            rows[d][slot] = r['result']
    return {'days': [(first + timedelta(days=d)).isoformat() for d in range(7)], 'runs': rows}


def check_failures(runs, now, ingest_ok=True):
    """Failures in the 7 days: sync runs that report a failure, plus a Homebot Ingest whose last status is not ok.
    A missed run is not a Failure. Warn while the newest run passed, Fail when the newest run failed."""
    done = [r for r in runs if r['result'] != 'none']
    failed = [r for r in done if r['result'] == 'fail' and r['at'] >= window_start(now)]
    n = len(failed) + (not ingest_ok)
    if not n:
        return {'name': 'Failures, 7 days', 'state': 'ok', 'value': '0'}
    newest_failed = (bool(done) and done[-1]['result'] == 'fail') or not ingest_ok
    when = ''
    if failed:
        at = failed[-1]['at']
        when = f"{at:%a} at {at:%H:%M}"
    if not failed:
        finding = 'The last Homebot Ingest did not finish ok.'
    elif newest_failed:
        finding = f'{len(failed)} sync run{"s" if len(failed) > 1 else ""} failed this week, the newest one too.'
    else:
        finding = f'1 sync run failed this week, {when}. Later runs pass.' if len(failed) == 1 else f'{len(failed)} sync runs failed this week, the newest {when}. Later runs pass.'
    return {'name': 'Failures, 7 days', 'rank': 5, 'state': 'fail' if newest_failed else 'warn', 'value': str(n), 'finding': finding,
            'hint': 'Open the newest failed run.'}
