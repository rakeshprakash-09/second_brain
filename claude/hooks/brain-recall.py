#!/usr/bin/env python3
"""UserPromptSubmit hook: add the top matching Agent Brain notes to context. Read-only, never blocks."""
import datetime, json, math, re, sys
from pathlib import Path

TOP = 3
MIN = 6.5  # lowest score that makes a hint. One rare word in the file name, topics or Summary passes; a few common words do not.
STOP = set("this that with from have will what when where which about there their would could should into than then them they your does just like make need want also been were more some such only very here the and for why how can are any all one two its not but you was has had our out get got did now new use way let see yes too who may off per via".split())
WORD = re.compile(r"[a-z0-9][a-z0-9_.-]{1,}[a-z0-9]")  # 3 or more characters: adb, ssh, wsl


def words(text):
    """Whole words of 3 or more characters, plus the parts of a joined word (`agent-brain-dashboard` also gives `dashboard`)."""
    found = set(WORD.findall(text.lower()))
    return found | {p for w in found for p in re.split(r"[_.-]", w) if len(p) >= 3}


def meta(text, today=None):
    """Returns (outdated, age in days). The age counts from `verified:`, else `date:`; None when neither is a date."""
    head = text[4:].partition("\n---")[0] if text.startswith("---\n") else ""
    f = {m[1]: m[2].strip() for m in re.finditer(r"(?m)^(status|verified|date):(.*)$", head)}
    try:
        age = ((today or datetime.date.today()) - datetime.date.fromisoformat(f.get("verified") or f.get("date", ""))).days
    except ValueError:
        age = None
    return f.get("status") == "outdated", age


def rank(prompt, notes):
    """notes: {file name: text}. Returns [(score, name, matched words)], best first.
    A word counts more when few Notes have it, and double when it is in the file name, the topics or the Summary.
    shortcut: word match with no meaning; upgrade to embeddings if recall is poor."""
    terms = words(prompt) - STOP
    body = {n: words(t) for n, t in notes.items()}
    head = {n: words(n + " " + t.split("## Atoms")[0]) for n, t in notes.items()}
    weight = {t: math.log(len(notes) / df) for t in terms if (df := sum(t in b for b in body.values()))}
    scored = []
    for n in notes:
        hit = sorted((t for t in weight if t in body[n] or t in head[n]), key=lambda t: -weight[t])
        score = sum(weight[t] * (2 if t in head[n] else 1) for t in hit)
        if score >= MIN:
            scored.append((score, n, hit))
    scored.sort(key=lambda s: s[1], reverse=True)  # newer date first on ties
    return sorted(scored, key=lambda s: -s[0])[:TOP]


if __name__ == "__main__":
    d = json.load(sys.stdin)
    notes = {f.name: f.read_text(errors="replace") for f in (Path.home() / "brain" / "notes").glob("*.md")}
    lines = []
    for _, name, hit in rank(d.get("prompt", ""), {n: t for n, t in notes.items() if not meta(t)[0]}):
        m = re.search(r"## Summary\s+(.+)", notes[name])
        age = meta(notes[name])[1]
        lines.append(f"- ~/brain/notes/{name} (matched: {', '.join(hit[:5])}{f'; last verified or written {age} days ago' if age is not None else ''}): {(m.group(1) if m else '')[:300]}")
    if lines:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext":
            "Agent Brain notes that may relate to this prompt. They are hints and may be old. Newer date wins. Read a note before you rely on it, and verify against the real system.\n" + "\n".join(lines)}}))
