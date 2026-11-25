# Reading the sketch with code, not a vision model

**Decision (2026-11-25):** the sketch is read by code (thresholding, connected parts, contours, skeleton → straight segments). A model only answers the small unclear questions: is this cutout the letter A, B, X or something else (Jev), and is this large enclosed area a solid block or a room (Jev, then the user).

**Why**
- The user's principle: no AI, and no money, for what code can do.
- Spike: on the digital sketch, code alone found the geometry in 0.15 s (F1 0.997) and, with the letter question, gave the same balance numbers as the Opus vision trace. On the paper photo it found all walls, shapes and markers with matching balance numbers. ([spike](../spikes/README.md#1-reading-the-sketch-with-code))
- Opus was still better at intent on the photo: it bridged faint dashed pencil lines (code would make fake doors), recognised two nearly-closed cover shapes, and ignored the paper edge. All three are plain-code fixes (ticket: sketch reader).
- The browser editor avoids photo reading altogether, and is where the user fixes anything the reader got wrong.

**Consequences**
- A map needs exactly one A, one B and one X; anything else asks the user (Jev's two letter errors were confident, so probabilities alone don't catch them).
- Photo metadata is stripped before reading.

**Port (#49, 2026-11-25):** the code reader lives in `backend/app/reader/` (`read_sketch(image, width_m=80.0) -> Reading`). Pixels become metres with square pixels: the image is `width_m` wide and `width_m * h / w` deep, y down. Transparent PNG backgrounds count as white paper. A `Reading` holds walls, covers and unlabelled marker blobs, with `markers_confirmed = False`; it is deliberately not a `Layout`, because the reader cannot tell A, B and X apart (and the digital sample's letters are not even blobs yet). `reading.to_layout(markers)` builds the Layout once #54/#55 have found exactly one of each, so no made-up marker point can pass as a real one. Digital sample: F1 0.996 against the ink, 0.03 s. Paper photo: F1 0.83 (dashes, nearly-closed shapes and the paper edge are #50 to #52).
