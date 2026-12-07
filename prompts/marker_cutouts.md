---
name: marker_cutouts
version: "1"
model: typesafe/jev-1.14
purpose: "Reads the spawn and objective markers from small cutouts of the sketch."
---
## intro
Small cutouts from a hand-drawn game map. Each cutout is labelled before its image.

## label
Cutout {name}:

## question
What does cutout {name} show?

## options
- A: the hand-drawn capital letter A (marks team A's spawn)
- B: the hand-drawn capital letter B (marks team B's spawn)
- X: a hand-drawn X or cross (marks the objective)
- other: anything else: a drawn shape (triangle, box), a line, the paper edge, the desk or background
