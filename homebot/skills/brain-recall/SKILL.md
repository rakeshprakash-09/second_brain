---
name: brain-recall
description: Search the shared second brain (~/brain) before you answer about past work, decisions, setups, or bugs.
version: 1.0.0
metadata:
  hermes:
    tags: [memory, knowledge, search]
    category: productivity
---

# Brain recall

Use this skill when the user asks about past work, decisions, tool setups, or earlier bugs.

Use it too when he asks how the shared brain is built, whether some memory tool or pattern fits it, or to change the brain's structure. `references/multi-agent-memory-design.md` holds the surveyed landscape of proven multi-agent memory setups, the rules they all share, and the deltas that apply here.

1. Read `~/brain/AGENTS.md` once per session.
2. Search: `rg -i "<terms>" ~/brain`. Try synonyms, then broader single terms.
3. Read each matching file in full. Summaries lie, atoms do not.
4. Answer with the file path and date for each fact. Search `notes/` before `sessions/`. A Note wins over a Session digest in a conflict, whatever the date. Between files of the same kind, the newer date wins. Ignore a Note that a newer Note names in `supersedes:`.
5. If nothing matches, say so. Do not guess.

## The brain lags the machine — search the local store before saying "nothing"
A fresh note or digest is not on disk yet. A sync starts every 15 min while the laptop is awake and every 2 h from homebot. Ingest runs on the laptop every 15 min and stops while it sleeps, and on homebot every 2 h (a Telegram chat is digested after 6 h idle), so `brain-status` can report a recent `last ok` while the newest digest is days old. Work done in the last day or two is usually missing from `~/brain` and present in this machine's session store.

Before concluding a recent request has no record, query `~/.hermes/state.db`. One session continues across days, so sort by message time, not session start:

```bash
cd ~/.hermes && sqlite3 -separator ' | ' state.db "select distinct datetime(m.timestamp,'unixepoch','+5 hours','+30 minutes'), s.id, substr(replace(m.content,char(10),' '),1,120) from messages m join sessions s on s.id=m.session_id where m.timestamp > strftime('%s','<YYYY-MM-DD> 00:00:00')-19800 and (m.content like '%<term1>%' or m.content like '%<term2>%') limit 25;"
```

- Column names differ from the obvious guess: `sessions.started_at`, `messages.timestamp`, and `sessions` has **no** `created_at`. Dump the schema with `select sql from sqlite_master where name in ('sessions','messages')` instead of retrying a failing column.
- List recent sessions by title and size first to find the one to open: `select s.id, datetime(s.started_at,'unixepoch','+5 hours','+30 minutes'), s.message_count, coalesce(s.title,'') from sessions s order by s.started_at desc limit 20;` A long-lived session shows an old start date — cross-check `messages.timestamp`.
- The machine clock is the authority for "today" and "yesterday", not the session-start date in context. Run `date` before interpreting either.
- Skip the agent's own empty assistant rows: filter `role in ('user','assistant')` and non-empty `content` to read the actual turns.

## No hook
Recall is agent judgment plus explicit user prompts, by the owner's choice — do not re-propose a `pre_llm_call` hook. Measured for reference: brain is 320 files / 1.5 MB, warm `rg` scan 11 ms, a full hook round-trip 21–60 ms. Cheap in CPU, but it fires per LLM call and lexical prompt terms give noisy hits. If he says "check memory" or "look in the brain", search.

When he says a thing was done on a particular day, that is a fact about the session store, not the brain — go to `state.db` first (see above) and only then look for a note.

## Health check
`~/.hermes/scripts/brain-status` prints sync freshness, ingest age, note counts, and why sync is failing (laptop asleep vs key rejected). `STATUS: STALE` = replica not syncing.

## Sync between the two machines

homebot is the replica; the laptop is the master. `~/.hermes/scripts/brain-sync.sh` (cron `brain-sync`, every 2 h; the laptop also starts it every 15 min with `~/bin/brain-sync`) pulls `*-claude-*` files, pushes `*-hermes-*` files, and copies `AGENTS.md` down only.

- Preview first: `DRY=1 bash ~/.hermes/scripts/brain-sync.sh`. It aborts on more than 20 planned deletes.
- The script prints `master offline, skipping` and exits **0** when SSH fails — an unsynced brain looks identical to a clean run. Never report "sync ok" without seeing `sync ok <timestamp>`.
- It authenticates with the dedicated key `~/.ssh/brain_ed25519` under `IdentitiesOnly=yes` against `<user>@<laptop>:2222` (the WSL sshd, not the Windows one). Because of `IdentitiesOnly`, a key that is missing from that account's `authorized_keys` is reported the same way as a dead host — check both: `ssh -i ~/.ssh/brain_ed25519 -p 2222 -o IdentitiesOnly=yes <user>@<laptop> true`.
