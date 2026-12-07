---
name: shapes_block_or_room
version: "1"
model: typesafe/jev-1.14
purpose: "Tells a block of cover from a closed room in top-down pictures of the sketch."
---
## intro
Top-down pictures of areas on a hand-drawn shooter map. Each picture is labelled before it. Walls are black, low objects grey, and the closed-in area in question is tinted red.

## label
Area {name}:

## question
In the picture of area {name}, the red area is closed in and nothing leads into it. Is it a solid block or a room whose door was left out?

## options
- block: a solid block that nobody can enter, such as a building, rock or tower
- room: a room that people walk into, whose door the drawing forgot

## ask
A closed-in area of {area} m² near ({x}, {y}) has no way in. Is it a solid block, or a room with a missing door?
