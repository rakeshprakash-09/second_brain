---
version: 1
slug: "dashboard-static-index-html"
primary_target: "dashboard/static/index.html"
related_targets: ["dashboard/static/app.css","dashboard/static/app.js","dashboard/static/graph.js"]
---

# Surface brief: Agent Brain Dashboard (Overview and Graph)

Scope: `dashboard/static/` (both views). Mode: Operate.
Audience and job: the owner, a short look on laptop or phone. Confirm the Brain is healthy, then see what the Agents saved and read.
Constraints: health first; all content and data stay; API and server do not change; no internet requests; read-only.
Chosen direction: Histology Plate (owner's choice on 2026-11-13, sketch `.impeccable/mocks/decision/model-pick.html`).
Unresolved: no dark theme was requested; which content parts can be merged.

## Direction contract

THESIS: The Brain drawn as its own anatomy. Notes are cell bodies, shared topics are fibres. Refuses the grey admin dashboard of white rounded cards with one blue accent.

OWN-WORLD: Stain-violet rail `#2a1a47`; warm plate ground `#f3ece2`; paper panels `#fffaf2` with a 1px ink `#1b1410` edge and square corners; violet `#6a3fa0` for today and the selection; eosin pink `#e8718d` for the current view; red `#c8281e` for failures only. Figtree for UI and figures, Bitter for the name and the headline. Ink bars and ink dots. Each plate has a caption.

STORY: The owner reads the worst state and its action, then the six checks and the week of sync runs, then sees the Notes as tissue and opens one.

FIRST VIEWPORT: At 1440 x 900: rail 200px at the left (name, Overview, Graph, time of the data). Main column: state pill, headline finding at 27px, Health panel (checks at the left, 7 x 96 sync strip at the right), Agent use panel (Claude and Hermes). Right column 400px: plate of all Notes, then Recent Notes. Primary action: the link in the failing check.

Signature move: the Notes plate. Dots sized by Reads, curved fibres for shared topics, the selected Note in violet stain. A tap on the Overview plate opens the Graph. Motion: state changes only, 150 ms.

FORM: Neuroanatomy atlas plate, position 1 on the ordered list (the owner took the pick over the roll). seed:ebb699934f5d63d3

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
