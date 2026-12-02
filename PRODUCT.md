# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

One user: the owner of the Agent Brain. The owner opens the Dashboard on the laptop or the phone, over Tailscale. The visit is short and occurs some times each day or week. The job: confirm that the Brain is healthy, then see what the Agents saved and read.

## Product Purpose

The Agent Brain is a shared, plain-markdown long-term memory. AI Agents (Claude Code and Hermes) search it before they answer questions about the owner's past work. The Dashboard shows the state of that memory: sync and Ingest health, Agent use, the Notes, and the links between Notes. Success: the owner knows in one look if an action is necessary, and which one.

## Positioning

The Dashboard reads the real Brain files and logs at request time. It stores nothing and changes nothing.

## Operating Context

- Served from the Master copy (WSL) at `http://localhost:8788` and on the Tailscale address of WSL (ADR 0005). The graph site is on port 8789.
- Two views: Overview (health first, then Agent use, then Notes) and Graph (Notes linked by shared topics).
- Sync runs each 15 minutes from the Master copy. The laptop sleeps often; a missed run is not a Failure.

## Capabilities and Constraints

- Read-only (ADR 0003). The Dashboard never writes to the Brain.
- Python 3.13 standard library server; static page; no build step, no pip, no venv.
- No internet requests from the page. Homebot serves the fonts and scripts.
- API: `/api/overview`, `/api/graph`, `/api/note?name=`.
- The Overview keeps health first (confirmed 2026-11-13).
- Use the terms in `GLOSSARY.md` (Brain, Note, Agent, Master copy, Session digest, Owner).
- Open decision: which content parts can be removed or merged. Default until decided: all content and data stay.

## Brand Commitments

- Name: Agent Brain (not "Second Brain").
- UI text follows Simplified Technical English: short sentences, one word for one meaning.
- The look approved on 2026-10-28 is replaced (owner decision, 2026-11-13). The owner's faults with it: it looks generic, it is too pale and flat, and it does not feel like a brain.

## Evidence on Hand

- Live data from the API on Homebot. Fixture scenarios (`mixed`, `ok`, `offline`, `failed`) with `DASHBOARD_FIXTURES=1`.
- No logo and no brand assets exist. Do not invent them as facts.

## Product Principles

1. The worst state comes first, with one sentence that names the action.
2. Show the knowledge, not only the pipes: Notes, topics and links must have presence.
3. Colour reports state. A quiet page means a healthy Brain.
4. Read-only and honest: show the age of each figure; never show stored or invented data.
5. One look on a phone must be sufficient.
