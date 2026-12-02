#!/usr/bin/env python3
"""Stop hook: once per long session, remind the user to run /brain-save. Never blocks, never writes notes."""
import json, sys
from pathlib import Path

MIN_TOOL_CALLS = 25  # shortcut: crude "long session" proxy, tune if the reminder is too noisy or too rare
d = json.load(sys.stdin)
if d.get("stop_hook_active"):
    sys.exit(0)
marks = Path.home() / ".claude" / ".brain-save-reminded"
mark = marks / str(d.get("session_id", "unknown"))
try:
    text = Path(d["transcript_path"]).read_text(errors="replace")
except (KeyError, OSError):
    sys.exit(0)
if mark.exists() or text.count('"type":"tool_use"') < MIN_TOOL_CALLS:
    sys.exit(0)
marks.mkdir(parents=True, exist_ok=True)
mark.touch()
print(json.dumps({"systemMessage": "Brain: this session solved things worth keeping? Run /brain-save to write a note."}))
