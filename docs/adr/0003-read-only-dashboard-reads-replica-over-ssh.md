# The Dashboard is read-only and reads the Replica over SSH

Status: location part superseded by ADR 0004, then by ADR 0005 (the Dashboard runs on the Master copy and reads the Replica over SSH again). The read-only rule still applies.

The Dashboard shows the health of both machines. It never triggers a Sync window, an Ingest, or a Note save. It reads the Replica with read-only SSH commands (a file listing and a log tail).

We considered a write-capable Dashboard with "sync now" and "save note" buttons. We rejected it. A web page that writes to the Brain breaks the one-Owner rule from ADR 0001, and the terminal commands already work.

## Consequences

- The Dashboard shows Drift but cannot repair it. A person runs `~/bin/brain-sync`.
- When the Replica is unreachable, the Dashboard reports that as a Failure and shows no Replica data.
- Adding any write action later needs a new ADR.
