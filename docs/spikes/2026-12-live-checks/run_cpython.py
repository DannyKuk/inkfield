"""Runs bench.py in CPython: `python run_cpython.py <repo>/backend cpython.json`."""

import sys

sys.path[:0] = [sys.argv[1], "."]
import bench

with open("layouts.json") as f, open(sys.argv[2], "w") as out:
    out.write(bench.run(f.read()))
