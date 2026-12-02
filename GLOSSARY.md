# Agent Brain

A shared, plain-markdown long-term memory that AI agents search before they answer questions about the owner's past work.

## Language

**Brain**:
The one shared long-term memory of all Agents, a folder of dated markdown files that all agents read and write. An Agent recalls from it by search, not by automatic loading.
_Avoid_: Second brain (as a noun for the folder), vault, knowledge base

**Master copy**:
The Brain on the laptop that holds the authoritative version (this WSL2 laptop, at `~/brain`).
_Avoid_: Primary, origin, server

**Replica**:
The synced copy of the Brain on the other laptop, usable offline.
_Avoid_: Mirror, backup, clone

**Agent**:
An AI tool that reads or writes the Brain. Today: Claude Code and Hermes.
_Avoid_: Bot, assistant, client

**Native memory**:
The small memory that one Agent loads automatically at the start of a session, private to that Agent (`CLAUDE.md` and Claude memory files, or Hermes `MEMORY.md`). It points the Agent to the Brain and states the search rule.
_Avoid_: Brain, context

**Note**:
A durable, hand-saved file in `notes/`, one topic per file, written through a save command.
_Avoid_: Memo, entry, record

**Session digest**:
An auto-generated summary of one agent chat session, stored in `sessions/` and tagged with its source agent. A Note outranks a Session digest in a conflict.
_Avoid_: Transcript, log, summary

**Supersede**:
A newer Note names an older Note in its `supersedes:` field. Recall then ignores the older Note. The older file is never edited.
_Avoid_: Replace, overwrite, deprecate

**Atom**:
An exact fact inside a Note or Session digest: a command, error message, fix, or decision with its reason.
_Avoid_: Snippet, fact, bullet

**Owner**:
The one Agent whose name is in a file's name. Only the Owner writes or appends to that file.
_Avoid_: Author, writer

**Sync window**:
A run in which the Replica exchanges files with the Master copy. Two schedules start it: cron on the Master copy every 15 minutes, and the Hermes scheduler on the Replica every 2 hours at minute 30. It runs only while the Master copy's WSL is up.
_Avoid_: Backup, mirror job

**Rules file**:
The file `AGENTS.md` in the Brain that tells every Agent how to search and write. The Master copy owns it, and it syncs one way to the Replica.
_Avoid_: CLAUDE.md (as the shared name), schema

**Ingest**:
The scheduled job that turns new agent sessions into Session digests.
_Avoid_: Sync, import, pipeline

**Inbox**:
The folder `inbox/` for raw pasted text that is not yet a Note.
_Avoid_: Drafts, scratch

**Dashboard**:
The read-only web view of the Brain's health and content, served by the Master copy to devices on the tailnet: sync and Ingest status, Failures, Drift, Agent use, Notes, and a link to the graph site (Quartz: Notes and topics as nodes). It never changes the Brain.
_Avoid_: Admin panel, monitor, console

**Drift**:
A file that exists on only one of the Master copy and the Replica, or that differs in size, after a Sync window.
_Avoid_: Conflict, mismatch

**Failure**:
A recorded event where a Sync window or an Ingest did not finish as planned, or where a schedule missed 2 windows.
_Avoid_: Error, incident

**Save rate**:
The number of Notes that an Agent saved, divided by the number of its sessions, in a time period.
_Avoid_: Capture rate, note ratio

**Read**:
One event where an Agent opens a Note file. A search hit that does not open the file is not a Read.
_Avoid_: View, hit, recall
