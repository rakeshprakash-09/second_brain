# Shared memory for several agents — the surveyed landscape

Read this when the user asks whether some memory tool, pattern or restructure
fits the two-machine brain. It answers three questions: what is proven, what do
all the good ones agree on, and what should this brain change.

## Verdict first

This brain already sits in the strongest family: markdown, git, one Owner per
file, derived state rebuildable, no database. The existing rules in
`~/brain/AGENTS.md` name all five of the shared conventions below. Do not
propose a move to a service, a graph database or an embeddings index.

## The four families (stars checked 2026-11 via the GitHub API)

| Project | Stars / licence | Shape | Verdict |
|---|---|---|---|
| `mcncarl/agent-memory-vault` | 350, MIT | Markdown source of truth + git + SQLite FTS + session claims + closeout | Closest match to this brain. Steal from it. |
| `basicmachines-co/basic-memory` | 4.7k, AGPL-3.0 | Markdown + wikilinks + MCP server; cloud sync uses rclone | Proven, heavy. Only if semantic search is needed. |
| `thedotmack/claude-mem` | 119k, Apache-2.0 | A second agent records each session, compresses it, injects an index next session | Mass market. Skip: vendor account, payment method, analytics on by default, per-session log rather than shared memory. |
| Mem0 / Zep-Graphiti / Letta / Cognee | varies | Vector or graph store plus an extraction model per turn | Wrong shape for SSH and git sync. |

Design templates, not memory engines: `federicodecillia/ai-second-brain` (one
canonical `AGENTS.md` with `CLAUDE.md` and `GEMINI.md` symlinks, PARA folders, a
scheduled `maintenance.md` run, CI that smoke-tests the new-user flow) and
`georgeracu/obsidian-agent-vault` (agents read `AGENTS` at session start).

Ancestry worth knowing: Karpathy's
[llm-wiki gist](https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)
— the wiki is a compounding artifact, the agent maintains it, Obsidian is only
the reader. This profile already has the `llm-wiki` skill for the same pattern.

## The five rules every proven setup shares

1. **One writer per file, or an append-only log.** A shared file is written with
   `>>`, never `>`. Overwrites are how one agent erases another's work.
2. **Markdown is the truth. Every index is derived and rebuildable.**
3. **Pull before work, push after.** One commit per change, scoped to that change.
4. **One canonical `AGENTS.md`.** Never keep the same rules twice in different words.
5. **If you cannot `git diff` it, do not trust it.**

## Why the failure mode matters

Anthropic's own tracker carries a concurrent-write race on the shared
auto-memory index: two sessions inside one repository read-modify-write the same
file with no lock, and one added index line is lost. It was closed as a
duplicate with no locking added.

The one-Owner-per-file rule prevents exactly that. Say so when the topic comes
up — this brain is ahead of the tooling on this point, and the argument is
evidence, not preference.

## Why file-based wins over semantic memory here

The two machines sync over SSH. A markdown tree needs only git: clone, pull,
push, one bare remote. A vector or graph store adds a service, a database and an
extraction model per turn, and every one of them has to be reachable from both
machines. Published comparisons of these engines measure retrieval quality, not
sync cost, so they read as better than they are for this topology.

## Deltas worth applying to `~/brain`

1. **Expiry on a lock.** `~/brain` already carries `.sync.lock` and
   `.ingest-hermes.lock`. Add one rule to `AGENTS.md`: a lock older than 2 hours
   may be deleted by any agent, so a killed session does not hold a file for ever.
2. **A closeout step.** `brain-sync` already commits. Add an audit line per
   session: what changed, by which agent. This is the one piece of
   `mcncarl/agent-memory-vault` still missing here.
3. **Skip the index.** That project adds SQLite FTS because its vault is large.
   This one is a few hundred files and `rg` answers in milliseconds. Add an index
   when `rg` feels slow, not before.

## Config that is already settled — do not re-propose

- **No `CLAUDE.md` symlink to `AGENTS.md`.** Claude Code reads a repository's
  `AGENTS.md` in place of `CLAUDE.md`. The symlink is for agents that read
  neither; it is dead weight here.
- **No cloud memory service.** The brain syncs over a dedicated SSH key with
  `IdentitiesOnly=yes`; a hosted store adds an account and a second authority
  for the same data.
- **No hook on every LLM call.** Measured and declined in `brain-recall`.
