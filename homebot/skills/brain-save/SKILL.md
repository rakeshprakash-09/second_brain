---
name: brain-save
description: Save a non-obvious learning (exact commands, fixes, decisions) as a note in the shared second brain.
version: 1.0.0
metadata:
  hermes:
    tags: [memory, knowledge, notes]
    category: productivity
---

# Brain save

Use this skill when you solved something non-obvious, or when the user asks you to save knowledge.

1. Read `~/brain/AGENTS.md` for the note schema.
2. Write `~/brain/notes/YYYY-MM-DD-hermes-<slug>.md` (kebab-case slug).
   If a `hermes` note on the topic exists, append a dated section instead.
   If the new fact corrects an atom in that note, change the atom in place and start it with `(corrected YYYY-MM-DD)`. Do not keep the wrong atom with a "CORRECTION" line below it. The master keeps the old text in git.
   Never edit a file whose name carries another agent's name.
3. Use the schema: frontmatter (`date`, `agent: hermes`, `topics`, optional `supersedes:` with the file names of older Notes this Note replaces; never edit those files; optional `verified: <today>` when you checked the facts against the real system, `checks: <path>` when the Note describes one file, and `status: outdated` in your own older Note whose facts are no longer true), then `## Summary` phrased as the question future-me would ask, then `## Atoms` with EXACT commands, error messages, fixes, and decisions with a one-line why.
4. Topics: first run `~/.hermes/scripts/brain-topics`. It lists the 40 most used topics. Use an existing topic when one fits. Use at most 6 topics: one project topic plus 2 to 5 subject topics. Add a new topic only for the main subject of the Note. After you write the Note, run `~/.hermes/scripts/brain-topics <file>`. When it exits with 1, remove topics until it passes.
5. Keep it under 60 lines. Quote real values. Never paraphrase a command.
6. Report the file path. The next sync copies it to the other laptop.
