#!/usr/bin/env python3
"""Read-only probe of Homebot (the Replica). The Dashboard on the Master copy starts it over SSH. It prints one JSON object and writes nothing.
The Hermes database holds 250 MB and a live log, so the Dashboard cannot copy it: this probe reads it here and sends the answers."""
import json
import os
from datetime import datetime
from pathlib import Path

import agents
import ingest
import probe
import reads

HOME = Path.home()
BRAIN = Path(os.environ.get('BRAIN_DIR', '~/brain')).expanduser()
SYNC_LOG = Path(os.environ.get('SYNC_LOG', '~/.hermes/logs/brain-sync.log')).expanduser()
HERMES_DB = Path(os.environ.get('HERMES_DB', '~/.hermes/state.db')).expanduser()
HERMES_JOBS = Path(os.environ.get('HERMES_JOBS', '~/.hermes/cron/jobs.json')).expanduser()


def replica(now=None):
    now = now or datetime.now().astimezone()
    return {'probed_at': now.isoformat(timespec='seconds'), 'sync_log': probe._tail(SYNC_LOG, 400_000), 'job': ingest.read_job(HERMES_JOBS),
            'files': probe.list_files(BRAIN), 'hermes_searches': agents.hermes_searches(HERMES_DB, now),
            'hermes_reads': reads.hermes_reads(HERMES_DB, str(HOME), probe.note_names(BRAIN), now)}


if __name__ == '__main__':
    print(json.dumps(replica()))
