"""A run's layout versions from a copy of the app's checkpoint DB: extract.py <copy.sqlite> <run id> <out dir>."""

import json
import sqlite3
import sys

from langgraph.checkpoint.sqlite import SqliteSaver

db, run_id, out = sys.argv[1:4]
saver = SqliteSaver(sqlite3.connect(db, check_same_thread=False))
values = saver.get({"configurable": {"thread_id": run_id}})["channel_values"]
for v in values["layout_versions"]:
    print(v["version"], v["stage"], v.get("round"), v.get("option"), v["note"])
    with open(f"{out}/v{v['version']}.json", "w") as f:
        json.dump(v["layout"], f, indent=1)
