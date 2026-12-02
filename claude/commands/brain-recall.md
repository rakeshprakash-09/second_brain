Recall from my Agent Brain (formerly called Second Brain): $ARGUMENTS

1. Search `~/brain/notes` first, then `~/brain/sessions`: `rg -i "<terms>" ~/brain/notes`. Try synonyms, then broader single terms. Skip any Note that a newer Note names in `supersedes:`.
2. Read the matched files fully — summaries lie, atoms don't.
3. Answer citing file path + date for each fact. Tag each fact `[note]` or `[digest]`. A Note wins over a digest in a conflict. Otherwise the newer date wins.
4. If nothing is found, say so plainly instead of guessing.
