Save knowledge to my Agent Brain (formerly called Second Brain).

What to save: $ARGUMENTS (if empty: the most useful non-obvious thing from the current conversation).

1. Target file: `~/brain/notes/YYYY-MM-DD-claude-<slug>.md` (kebab-case slug). If a `claude` note on the topic already exists, append a dated section instead of duplicating. If the new fact corrects an atom in that note, change the atom in place and start it with `(corrected YYYY-MM-DD)`. Do not keep the wrong atom with a "WRONG above" line: git keeps the old text (`git -C ~/brain log -p`). Never edit files named for another agent.
2. Follow the schema in ~/brain/AGENTS.md: frontmatter (date, agent: claude, topics), ## Summary phrased as the question future-me would ask, ## Atoms with EXACT commands / fixes / error messages and decisions with one-line why. Add `supersedes: <file names>` to the frontmatter only if this Note replaces an older Note. Add `verified: <today>` when you checked the facts against the real system. Add `checks: <path>` when the Note describes one file (for example a cron file). Set `status: outdated` in your own older Note when its facts are no longer true.
3. Topics: first run `brain-topics`. It lists the 40 most used topics. Use an existing topic when one fits. Use at most 6 topics: one project topic plus 2 to 5 subject topics. Add a new topic only for the main subject of the Note. After you write the Note, run `brain-topics <file>`. When it exits with 1, remove topics until it passes.
4. Keep it under 60 lines. Quote real values, never paraphrase commands.
5. Report the file path when done.
