# Showcase: product video plus a recorded sandbox, no hosted live app

**Decision (2026-11-25):** the showcase is a product video and a small static sandbox that replays saved real runs. The live app runs locally (and in the review).

**Why**
- A hosted live app spends model money on every visitor, exposes the key to abuse and needs Blender on a server.
- A replay can't break in review week (no outage, no rate limit).
- Model: molecula.dkwebsite.de: a real live 3D view, a walkthrough labelled "Recorded with …", a stats row.

**Rules**
- What looks interactive is interactive (3D, theme switch, dragging spawns/X with the real rule checks in JavaScript). What is recorded (model decisions, bot results) says so. Nothing pretends to be a live model call.
- The showcase must match the current project: it is generated from saved runs with one command and updated when the project changes.
