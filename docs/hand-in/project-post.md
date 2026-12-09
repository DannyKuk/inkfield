# Project post (draft, not posted)

The ready-to-paste text for a public project post, with the cover image [`project-post-cover.png`](project-post-cover.png) (1600x1000, 16:10). Everything between the two lines below goes into the description field. Section lines like "What it does" become headings with the editor's Paragraph menu, and lists become bullet lists. Pasted Markdown is not rendered. Each `[Image: …]` line marks where to insert that image with the editor's image button; the line under it is its caption.

**Title:** Inkfield: sketch a shooter map, bots playtest it, you approve the fixes

---

Draw a shooter map on paper. Inkfield turns it into 3D, lets bots playtest it, and proposes fixes you approve until the map is fair.

What it does

Inkfield is for people who are not level designers and want to try a map idea. You take a photo of a sketch or draw in the browser. Code reads the walls, cover and the A, B and X markers and checks 12 map rules: spawns far apart, no spawn camping, passages wide enough and more. Then two bot teams play 4,000 rounds each way. If the map is unfair, an agent proposes the smallest change that helps, starting with spawns and changing walls last. You see one to three options with numbers and approve one or skip. Nothing on your drawing changes without your OK. At the end Blender builds a themed scene (Industrial or Desert) that you walk through in the browser and export as .glb.

[Image: project-post-fix-card.png]
A fix card in the app: round 2 proposes moving the objective. A wins 52.6% over both arrangements instead of 64.1%, both arrangements land in the fair band, and nothing on your map changes until you approve or skip.

How the AI works

- Code does everything it can check. OpenCV reads the sketch, the rules and the bots are plain code, and none of them calls a model.
- A small decision model only answers typed questions such as "is this letter A, B or X?". A count check backs it up, and when it is unsure the app asks you.
- One fixed LangGraph workflow, not a free agent. It saves its state after every step and pauses for your answer; a killed server resumes where it stopped.
- In a fix round a cheap model proposes up to three changes. Code validates them, the bots test every option, and the best are re-tested with sides swapped before you see them.
- A full run costs about 1 to 2 cents. Every model call can be recorded and replayed, so tests and the Docker demo never call a model.

[Image: project-post-flow.png]
One fixed workflow: code reads, checks and playtests; a model only proposes fixes and answers small typed questions.

How I know it works

- Sketch reading: 48 of 48 sketches become a map (40 generated, 8 hand-drawn); wall F1 0.98 to 0.99; 144 of 144 markers right.
- Rules: 1,456 of 1,458 example cases pass.
- Fix agent: four models met the goal in 23 to 24 of 24 sessions; random changes in 11 of 24.
- Safety: 0 of 23 prompt-injection checks followed, 0 metadata items left in uploaded photos, 0 unapproved changes.

[Image: project-post-evals.png]
All four models beat random fixes. Between them it is a tie: too few runs to separate them. Change cost is how big the edits are; lower is smaller.

Model spend for all evals: $10.45.

What I learnt

Between the four models the fix agent is a tie. 24 runs on 8 maps are too few to tell them apart, so the app keeps the cheap model it already used instead of claiming a winner. The bigger lesson: use a model only where code can't do the job. Every rule that could be written down as code became code, and that made the whole app testable and cheap.

Honest limits: the bots show whether a map is balanced for bots, not whether real players enjoy it, and 8 hand-drawn photos is a small sample.

Built with

Python, FastAPI, LangGraph, OpenCV, SQLite, ChromaDB, headless Blender, Next.js, three.js; models via OpenRouter, recorded and replayed; Docker.

Try it

Watch a saved run in 3D and make the call yourself: https://inkfield.dkwebsite.de

[Image: project-post-scene.png]
The whiteboard map at the end of a run in the app: round 1 skipped, two fixes approved, built in the Industrial theme. Bots say fair: team A wins 50.6%, 50.8% with sides swapped.
Code (MIT): https://github.com/DannyKuk/inkfield

---

## To fill in when posting

- [ ] Cover image: upload `project-post-cover.png`
- [ ] Inline images: fix card, flow, evals, scene (where the `[Image: …]` lines are)
- [ ] "Looking for": New job
- [ ] Links: project link https://inkfield.dkwebsite.de, plus LinkedIn
- [ ] Numbers: re-check against the README the day it is posted
- [ ] The form has more steps after the description that have not been seen yet; check them when posting
