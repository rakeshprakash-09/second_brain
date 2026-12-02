# A Note outranks a Session digest, whatever the date

Recall used one rule: the newer file wins. Session digests are machine-written and about 30 times more numerous than hand-saved Notes. A new digest can restate an old guess and beat a Note that a person checked. We now search `notes/` first and let a Note win over a digest in a conflict. Between files of the same kind, the newer date still wins. A Note can retire an older Note with `supersedes:`.

## Consequences

- Every Agent reads the rule from `AGENTS.md`. It syncs one way to the Replica, so Hermes follows the same rule.
- A wrong Note stays authoritative until a person writes a superseding Note.
- A Supersede never edits the old file, so the one-Owner rule from ADR 0001 holds.
