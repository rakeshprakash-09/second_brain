---
name: Agent Brain Dashboard
description: The Brain drawn as a histology plate. Ink on a warm plate ground, a stain-violet rail, square paper panels.
colors:
  plate-ground: "#f3ece2"
  paper: "#fffaf2"
  paper-raised: "#efe6d8"
  rule: "#dfd3c2"
  ink: "#1b1410"
  ink-muted: "#6b5d55"
  stain-violet: "#6a3fa0"
  stain-tint: "#e6daf5"
  rail-violet: "#2a1a47"
  rail-ink-muted: "#c0b2dc"
  eosin-pink: "#e8718d"
  failure-red: "#c8281e"
  warning-brown: "#8f3b12"
typography:
  headline:
    fontFamily: "Bitter, Georgia, serif"
    fontSize: "27px"
    fontWeight: 600
    lineHeight: 1.25
  title:
    fontFamily: "Bitter, Georgia, serif"
    fontSize: "18px"
    fontWeight: 600
    lineHeight: 1.3
  figure:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "20px"
    fontWeight: 800
    lineHeight: 1.3
  body:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "Figtree, system-ui, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.45
  code:
    fontFamily: "Geist Mono, monospace"
    fontSize: "0.9em"
rounded:
  none: "0px"
spacing:
  sm: "8px"
  md: "20px"
  lg: "28px"
components:
  panel:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "20px"
  rail:
    backgroundColor: "{colors.rail-violet}"
    textColor: "{colors.plate-ground}"
    width: "200px"
  rail-link-current:
    backgroundColor: "{colors.eosin-pink}"
    textColor: "{colors.ink}"
    height: "44px"
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.none}"
    height: "40px"
    padding: "0 16px"
  button-primary-hover:
    backgroundColor: "{colors.stain-violet}"
  pill-warn:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.none}"
  pill-fail:
    backgroundColor: "{colors.failure-red}"
    textColor: "#ffffff"
    rounded: "{rounded.none}"
---

# Design System: Agent Brain Dashboard

## Overview

A working dashboard drawn as a plate from a neuroanatomy atlas. The ground is warm plate paper. Panels are square, with a 1px ink edge. Data is ink. One violet marks today and the selection. A violet rail at the left holds the name and the two views. Notes are dots and shared topics are fibres, so the knowledge has a picture, not only the pipes. The look serves the first job: read the worst state, then the six checks.

## Colors

Restrained strategy: tinted neutrals plus roles for state.

- **Plate ground** (`#f3ece2`) is the page. **Paper** (`#fffaf2`) is every panel and the dialog. **Paper raised** (`#efe6d8`) is hover, code blocks and chips.
- **Ink** (`#1b1410`) is text, bars, passed runs, Claude dots and the primary button.
- **Stain violet** (`#6a3fa0`) marks today, the selected Note, the pressed figure and the lit fibres. Only these.
- **Eosin pink** (`#e8718d`) marks the current view in the rail. Only this.
- **Failure red** (`#c8281e`) marks failures only: a failed run, a failing figure, a Fail pill.
- **Rail violet** (`#2a1a47`) is the rail and the dialog backdrop.

## Typography

- **Bitter 600** is the voice of the name, the headline finding and Note titles in the reader and the detail panel.
- **Figtree** carries all UI text and figures. Figures use weight 800 with tabular numbers.
- **Geist Mono** is for shell commands in hints only.
- Fixed scale: 12, 14, 15, 20, 27 px. No fluid type.

## Layout

A fixed 200px rail, then a main column and a 400px side column (Notes plate, Recent Notes, Most read). The main column holds Health first, then Agent use. Under 1180px the columns stack. Under 760px the rail becomes a top bar. Touch targets are at least 44px on the rail and 40px on buttons. Gap between panels is 20px.

## Elevation & Depth

Flat. Panels have no shadow. The only shadow is the Note dialog, with a large soft blur. Hover on the plate draws a 2px violet outline.

## Shapes

All corners are square (0px). Dots are circles. Fibres are shallow curves with a fixed bend. Pills have a 1px ink border.

## Components

- **Panel:** paper, 1px ink edge, 20px padding.
- **Plate:** the Notes picture. Dots are sized by Reads in 30 days. Claude is a solid dot, Hermes is a hollow dot. Fibre width shows the count of shared topics. It is a link to the Graph.
- **Sync strip:** 7 rows by 96 cells. Passed is ink, today is violet, failed is red, no run is pale.
- **Figure tab:** a pressed tab has a 3px violet underline.
- **Pill:** Warn is solid ink, Fail is solid red, Master offline is dashed.

## Do's and Don'ts

- Do keep violet for today and the selection. Keep red for failures.
- Do keep the headline finding first, with the action in the sentence.
- Do not add rounded corners or soft shadows.
- Do not add colour to inactive states.
- Do not use Geist Mono for labels or figures.
