"""Agent use: Notes saved and Sessions from file names, Hermes searches from state.db. All counts are per day, 30 days, today last."""
import json
import re
import sqlite3
from datetime import datetime, time, timedelta

DAYS = 30
SEARCH = re.compile(r'\b(rg|grep|find)\b')


def agent_of(name):
    m = re.search(r"-(claude|hermes)-", name)
    return m.group(1) if m else "other"


def file_day(p):
    m = re.match(r"\d{4}-\d{2}-\d{2}", p.name)  # synced files get a new mtime, so prefer the date in the name
    return datetime.strptime(m[0], "%Y-%m-%d").date() if m else datetime.fromtimestamp(p.stat().st_mtime).date()


def daily(brain, today):
    """Notes saved (file names in notes/) and Sessions (Session digests in sessions/) per Agent per day."""
    out = {a: {'saved': [0] * DAYS, 'sessions': [0] * DAYS} for a in ('claude', 'hermes')}
    for folder, metric in (('notes', 'saved'), ('sessions', 'sessions')):
        for p in (brain / folder).glob('*.md'):
            age = (today - file_day(p)).days
            if agent_of(p.name) in out and 0 <= age < DAYS:
                out[agent_of(p.name)][metric][DAYS - 1 - age] += 1
    return out


def hermes_searches(db, now):
    """Brain searches per day: a `terminal` call whose command names `brain/` and runs rg, grep or find. None when the database cannot be read.
    An estimate: a path written as $HOME/brain, or a search after a cd, is missed."""
    first = now.date() - timedelta(days=DAYS - 1)
    since = datetime.combine(first, time(), tzinfo=now.tzinfo).timestamp()
    out = [0] * DAYS
    try:
        con = sqlite3.connect(f'file:{db}?mode=ro', uri=True, timeout=5)
        try:
            rows = con.execute("SELECT timestamp, tool_calls FROM messages WHERE role = 'assistant' AND timestamp >= ? AND tool_calls LIKE '%brain/%'", (since,)).fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    for ts, calls in rows:
        idx = (datetime.fromtimestamp(ts, now.tzinfo).date() - first).days
        try:
            for call in json.loads(calls):
                fn = call['function']
                cmd = json.loads(fn.get('arguments') or '{}').get('command', '') if fn.get('name') == 'terminal' else ''
                out[idx] += 'brain/' in cmd and bool(SEARCH.search(cmd))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # a row whose tool_calls is not the shape we know is not a search
    return out


def claude_searches(counts, today):
    """The 30-day series from the probe's {'YYYY-MM-DD': n}, or None when the probe has no such field."""
    if counts is None:
        return None
    return [counts.get((today - timedelta(days=DAYS - 1 - i)).isoformat(), 0) for i in range(DAYS)]


def view(today, series, claude_offline=False, claude_as_of=None):
    """The JSON for the page. series: {'claude'|'hermes': {'saved': [30], 'sessions': [30], 'searches': [30] or None}}.
    The figures are the last 7 days. Save rate is Notes saved divided by Sessions."""
    out = {'days': [(today - timedelta(days=DAYS - 1 - i)).isoformat() for i in range(DAYS)]}
    for agent, s in series.items():
        week = {m: (sum(v[-7:]) if v is not None else None) for m, v in s.items()}
        week['rate'] = week['saved'] / week['sessions'] if week['sessions'] else None
        out[agent] = {**s, 'week': week}
    out['claude']['offline'] = claude_offline
    out['claude']['as_of'] = claude_as_of  # set when the Claude figures come from an older probe
    return out
