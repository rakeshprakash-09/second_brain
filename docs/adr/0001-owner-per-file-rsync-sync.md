# Sync the Brain with rsync over SSH, one Owner per file

Two laptops share one Brain. We chose `rsync` over SSH, run on the Replica, instead of git or Syncthing. Git needs a remote, and at the time of the decision the WSL2 Master copy was not reachable without mirrored networking. Every file name carries its Owner agent, so only one laptop writes each file. `rsync --delete` can then follow the Owner without conflicts. A guard stops a run that would delete more than 20 files or that sees a missing or empty Brain folder. `AGENTS.md` is owned by the Master copy and syncs one way. `inbox/` never syncs.

## Consequences

- A file must be deleted on its Owner's laptop. A delete on the other laptop is undone by the next sync.
- Ingest must put the agent name in every file name, directly after the date. The sync reads the Owner only from that place (`????-??-??-<agent>-*.md`).
- The Master copy must accept SSH from the Replica. Since 2026-10-24 this is over Tailscale (`sshd` on `<master-tailnet-ip>:2222`). Before that date it was the LAN with mirrored networking.
- The sync always runs on the Replica. Two schedules start it: the Hermes scheduler on the Replica, and since 2026-10-27 the Master crontab through `bin/brain-sync`.
