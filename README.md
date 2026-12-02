# Agent Brain

A shared, plain-markdown long-term memory for AI agents.

Agent Brain lets two AI agents, Claude Code and Hermes, remember past work. Before an agent answers a question about earlier work, it searches the Brain. After it solves a non-obvious problem, it saves a Note. The Brain is a folder of dated markdown files. There is no database and no vector store. `ripgrep` does the search.

I use Agent Brain every day on two machines: a WSL2 laptop and an always-on home server.

![Dashboard overview, with sample data](docs/img/dashboard.png)

![Knowledge graph, with sample data](docs/img/graph.png)

The screenshots use the built-in sample data (`DASHBOARD_FIXTURES=1`), not real Notes.

## Features

- **Plain markdown memory.** You can read, search and back up each Note with ordinary tools.
- **Two agents, one memory.** Claude Code and Hermes read and write the same Brain.
- **Conflict-free sync.** Each file name contains its Owner agent. Only the Owner writes the file, so `rsync` can sync two machines without merge conflicts.
- **Automatic recall.** A Claude Code hook adds the 3 best-matching Notes to each prompt.
- **Session digests.** A scheduled job turns finished agent sessions into short summaries.
- **Health check.** `brain-doctor` checks the Brain rules and exits with 1 on a failure.
- **Read-only Dashboard.** A web page shows sync and Ingest health, agent use, the Notes, and a knowledge graph.
- **Knowledge graph.** [Quartz](https://quartz.jzhao.xyz/) builds a browsable site of the Notes. A custom force-directed graph shows Notes and topics.

## How it works

```
        Master copy (WSL2 laptop)                    Replica (home server)
  ┌──────────────────────────────────┐         ┌──────────────────────────────┐
  │ Claude Code ── hooks, commands   │         │ Hermes ── skills             │
  │        │                         │         │        │                     │
  │        ▼                         │  rsync  │        ▼                     │
  │   ~/brain/notes/*-claude-*.md  ◄─┼── SSH ──┼─► ~/brain/notes/*-hermes-*.md│
  │   ~/brain/sessions/              │Tailscale│   ~/brain/sessions/          │
  │        │                         │         │                              │
  │        ▼                         │         │                              │
  │ Dashboard :8788 ── graph :8789   │         │ replica_probe.py (over SSH)  │
  └──────────────────────────────────┘         └──────────────────────────────┘
```

- The **Master copy** holds the authoritative Brain and the rules file `AGENTS.md`.
- The **Replica** runs the sync every 15 minutes (started from the Master copy) and every 2 hours (started by Hermes).
- The **Dashboard** runs on the Master copy. It reads the Replica with one read-only SSH probe.

The design decisions are in [`docs/adr/`](docs/adr/). The terms are defined in [`GLOSSARY.md`](GLOSSARY.md).

## Repository layout

| Path | Contents |
|---|---|
| `bin/` | Master copy scripts: `brain-sync`, `brain-ingest`, `brain-doctor`, `brain-topics`, `brain-site`, deploy scripts |
| `claude/` | Claude Code hooks (`brain-recall.py`, `brain-save-reminder.py`) and commands (`/brain-recall`, `/brain-save`) |
| `homebot/` | Replica scripts: the sync, a status report, Hermes session Ingest, Hermes skills |
| `dashboard/` | The Dashboard: a Python standard-library server and a static page |
| `quartz/` | The Quartz settings, styles, and the custom graph script |
| `docs/adr/` | Architecture decision records |

## Requirements

- Python 3.13 (standard library only)
- `ripgrep`, `rsync`, `ssh`
- [Tailscale](https://tailscale.com/) between the two machines
- Node.js and npm, for the Quartz graph site only

## Setup

The scripts use fixed paths: the Brain at `~/brain`, this repository at `~/projects/second_brain`, and Hermes at `~/.hermes`. Change them if your setup is different.

1. Create the Brain folders on both machines:
   ```bash
   mkdir -p ~/brain/notes ~/brain/sessions ~/brain/inbox
   ```
2. On the Master copy, link the scripts into your `PATH`:
   ```bash
   mkdir -p ~/bin && ln -s "$PWD"/bin/brain-* ~/bin/
   ```
3. Set the host names for the sync:
   - `BRAIN_MASTER` (default `user@laptop`): the Master copy, as seen from the Replica.
   - `BRAIN_REPLICA` (default `homebot`): the Replica, as seen from the Master copy.
   - `HOMEBOT_HOST` and `DASHBOARD_HOST` (default `homebot`): the Replica, for the two deploy scripts.
4. Copy the Replica scripts with `bin/deploy-homebot`.
5. Add the cron jobs on the Master copy:
   ```cron
   */15 * * * * $HOME/bin/brain-ingest >> $HOME/brain/ingest.log 2>&1
   */15 * * * * $HOME/bin/brain-sync >/dev/null 2>&1
   ```
6. Install the Claude Code hooks and commands. Copy `claude/hooks/*.py` to `~/.claude/hooks/` and `claude/commands/*.md` to `~/.claude/commands/`. Then add the hooks to `~/.claude/settings.json`:
   ```json
   "hooks": {
     "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "python3 ~/.claude/hooks/brain-recall.py" }] }],
     "Stop": [{ "hooks": [{ "type": "command", "command": "python3 ~/.claude/hooks/brain-save-reminder.py" }] }]
   }
   ```
7. Start the Dashboard as a systemd user service:
   ```bash
   cp dashboard/agent-brain-dashboard.service ~/.config/systemd/user/
   systemctl --user enable --now agent-brain-dashboard
   ```
   Open `http://localhost:8788`. To see the Dashboard with sample data, run `DASHBOARD_FIXTURES=1 python3 dashboard/server.py`.

## Tests

```bash
(cd dashboard && python3 -m unittest test_dashboard)
python3 -m unittest bin/test_brain_doctor.py
(cd claude/hooks && python3 -m unittest test_brain_recall)
```

## Licence

MIT. See [`LICENSE`](LICENSE). The bundled fonts use the SIL Open Font License. `force-graph` uses the MIT licence. Quartz is downloaded at build time and uses the MIT licence.
