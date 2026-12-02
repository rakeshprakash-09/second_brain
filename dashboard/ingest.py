"""The Last Ingest check for the Homebot job, read from the Hermes scheduler file."""
import json
from datetime import datetime, timedelta

from sync_log import ago

WARN_AFTER, FAIL_AFTER = timedelta(hours=2.5), timedelta(hours=4.5)
HINT = 'Read the `brain-ingest` output in `~/.hermes/cron/output/`.'


def read_job(path):
    """The brain-ingest job as a dict, or None when the file or the job is missing or unreadable."""
    try:
        jobs = json.loads(path.read_text())['jobs']
        return next(j for j in jobs if j.get('name') == 'brain-ingest')
    except (OSError, ValueError, KeyError, StopIteration, TypeError):
        return None


def check_ingest_homebot(job, now):
    name = 'Last Ingest, Homebot'
    try:
        age = now - datetime.fromisoformat(job['last_run_at'])
    except (TypeError, KeyError, ValueError):
        return {'name': name, 'rank': 3, 'state': 'fail', 'value': 'Unknown',
                'finding': 'The Homebot Ingest job has no run time.', 'hint': 'Check the job `brain-ingest` in `~/.hermes/cron/jobs.json`.'}
    gap = ago(age).removesuffix(' ago')
    if job.get('last_status') != 'ok':
        return {'name': name, 'rank': 3, 'state': 'fail', 'value': ago(age), 'finding': 'The last Homebot Ingest did not finish ok.', 'hint': HINT}
    if age < WARN_AFTER:
        return {'name': name, 'state': 'ok', 'value': ago(age)}
    return {'name': name, 'rank': 3, 'state': 'warn' if age <= FAIL_AFTER else 'fail', 'value': ago(age),
            'finding': f'The Homebot Ingest has not run for {gap}.', 'hint': HINT}
