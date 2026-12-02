# The Dashboard runs on the Master copy and serves the graph site

Status: supersedes the location part of ADR 0004. The read-only rule of ADR 0003 still applies.

The Dashboard runs on the Master copy (WSL), as the systemd user unit `agent-brain-dashboard`, from the repository path. It binds to the Tailscale IP of WSL and to `127.0.0.1` (Windows reaches WSL there). Port 8788 is the Dashboard. Port 8789 is the graph site: the Dashboard serves the static output of Quartz, built by `bin/brain-site`. Quartz needs Node.js, and Homebot has none.

The Dashboard reads Homebot with one SSH probe, `dashboard/replica_probe.py`, started on Homebot (`ssh homebot python3 ~/agent-brain-dashboard/replica_probe.py`). Why a probe and not a copy: the Hermes database holds 250 MB and has a live log. `bin/deploy-dashboard` copies the Dashboard code to Homebot for this probe and restarts the unit on WSL. Nothing runs on Homebot between probes.

`bin/brain-sync` starts `bin/brain-site` in the background when a Note changed. The build replaces the link `~/.cache/brain-quartz/site` in one step, so the old site stays up during a build and after a failed build.

The user chose this move. ADR 0004 gave the reason for Homebot: it is always on, and the laptop sleeps.

## Consequences

- When the laptop sleeps or WSL stops, the Dashboard and the graph site are not reachable from any device. The `WSL Keepalive` task keeps WSL running, but not a sleeping laptop.
- Homebot no longer reports on the Master copy. The check "Master reachable" became "Homebot reachable". When the probe fails, the checks that need Homebot data show "off". Drift shows "off" and never counts an empty list as Drift.
- The other devices on the tailnet must reach WSL on ports 8788 and 8789 (an access rule in the admin console). Homebot reaches it today.
- No login, as in ADR 0004: the tailnet is the only access control.
