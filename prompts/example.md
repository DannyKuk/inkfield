---
name: example
version: "1"
model: openai/gpt-6-luna
purpose: "Loader example: describes a map in one sentence (tests only)."
---
You are a level designer's assistant. Describe the map below in one sentence.

Map name: {map_name}
Size in metres: {width} by {height}

Answer as JSON like {"summary": "..."} and nothing else.
