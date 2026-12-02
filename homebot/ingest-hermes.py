#!/usr/bin/env python3
"""Digest ended Hermes sessions (state.db) into ~/brain/sessions/YYYY-MM-DD-hermes-<source>-<id>.md.
Quiet on success (the Hermes no-agent job delivers stdout). Retries a failed session next run.
First run starts from now; --backfill-days N also digests the last N days."""
import argparse, fcntl, os, re, sqlite3, subprocess, sys, time

SOURCES = ("telegram", "subagent", "cli")
HERMES = os.path.expanduser("~/.local/bin/hermes")
DB = os.path.expanduser("~/.hermes/state.db")
BRAIN = os.environ.get("BRAIN_DIR", os.path.expanduser("~/brain"))
STAMP = os.path.join(BRAIN, ".last_ingest_hermes")
TOPICS_BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "brain-topics")
_top = subprocess.run([TOPICS_BIN], capture_output=True, text=True).stdout
TOPICS = ", ".join(l.split(None, 1)[1] for l in _top.splitlines() if l.strip())
PROMPT = """Digest this Hermes agent session transcript into a markdown note for a personal knowledge base. Output ONLY the note, starting with the line '---'. Use exactly this structure:
---
date: {date}
agent: hermes
topics: at most 6 comma-separated topics
---
# <short title>
## Summary
2-3 lines, phrased as the question future-me would ask to find this.
## Atoms
- EXACT commands, error messages, fixes that worked, file paths
- Decisions made + one-line why
Be terse. Do not invent anything not in the transcript.
Use an existing topic when one fits. Existing topics: {topics}

TRANSCRIPT:
"""



def clip(s, head, tail):
    """Keep the start and the end of a str or bytes that is longer than head + tail."""
    cut = "\n\n[... the middle of the session is cut ...]\n\n"
    return s if len(s) <= head + tail else s[:head] + (cut if isinstance(s, str) else cut.encode()) + s[-tail:]


ap = argparse.ArgumentParser()
ap.add_argument("--backfill-days", type=float)
ap.add_argument("--limit", type=int, default=50)
a = ap.parse_args()

os.makedirs(os.path.join(BRAIN, "sessions"), exist_ok=True)
lock = open(os.path.join(BRAIN, ".ingest-hermes.lock"), "w")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(0)  # another ingest is running
now = time.time()
if os.path.exists(STAMP):
    mark = float(open(STAMP).read())
else:
    mark = now - 86400 * a.backfill_days if a.backfill_days else now
    open(STAMP, "w").write(str(mark))

db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=30)
# Telegram sessions can stay open for days, so an open session counts as done after 6 h idle.
# The lower bound looks back 6 h so a session that goes idle late is not behind the watermark.
# A chat that resumes after its digest is digested again when it is idle again (the digest is older than the last message).
IDLE = 6 * 3600
rows = db.execute(
    "SELECT id, source, started_at, fin FROM (SELECT id, source, started_at, message_count, ended_at, "
    "COALESCE(ended_at, (SELECT MAX(timestamp) FROM messages m WHERE m.session_id = s.id)) AS fin "
    f"FROM sessions s WHERE source IN ({','.join('?'*len(SOURCES))})) "
    "WHERE message_count >= 4 AND fin > ? AND fin < ? - CASE WHEN ended_at IS NULL THEN ? ELSE 600 END "
    "ORDER BY fin LIMIT ?",
    (*SOURCES, mark - IDLE, now, IDLE, a.limit)).fetchall()

for sid, source, started, ended in rows:
    date = time.strftime("%Y-%m-%d", time.localtime(started))
    # Ids look like 20261022_203917_40b510; the first 8 chars are only the date, so use the random tail.
    out = os.path.join(BRAIN, "sessions", f"{date}-hermes-{source}-{sid.rsplit('_', 1)[-1][:8]}.md")
    if not os.path.exists(out) or os.path.getmtime(out) < ended:
        msgs = []
        for role, content in db.execute(
                "SELECT role, content FROM messages WHERE session_id=? AND active=1 "
                "AND role IN ('user','assistant') ORDER BY timestamp, id", (sid,)):
            if content and content.strip():
                msgs.append(f"{role}: {content.strip()[:3000]}")
        # shortcut: 60K chars per transcript (first 20K + last 40K, the fix is usually at the end); enough for digests.
        # Linux caps one argv string at 128 KiB, so cap bytes too.
        txt = clip(clip("\n\n".join(msgs), 20000, 40000).encode(), 40000, 80000).decode(errors="ignore")
        if txt:
            try:
                r = subprocess.run([HERMES, "-z", PROMPT.format(date=date, topics=TOPICS) + txt, "--ignore-rules"],
                                   capture_output=True, text=True, timeout=600)
                rc, err, note = r.returncode, r.stderr[-200:], r.stdout.strip()
            except subprocess.TimeoutExpired:
                rc, err, note = "timeout", "", ""
            i = note.find("---")  # the model sometimes writes a line before the note
            note = note[i:] if i >= 0 else ""
            if rc or not note:
                print(f"hermes ingest FAILED on session {sid}: rc={rc} {err}")
                sys.exit(1)  # keep the watermark: retry this session next run
            # The model sometimes writes today's date; "newer wins" needs the session date.
            note = re.sub(r"(?m)^date: .*$", f"date: {date}", note, count=1)
            open(out, "w").write(note + "\n")
            subprocess.run([TOPICS_BIN, "--trim", out])
    open(STAMP, "w").write(str(ended))
