#!/usr/bin/env python3
"""Loop 57 showcase: makes the fictional workspace's sessions look as old and idle as a real one gets, by writing
their created / last_activity / keep / remote_control in the showcase's own data folder (never the owner's).
Usage: age_sessions.py <file holding json {name: {"created_h": .., "idle_h": .., "keep": 0|1, "remote": 0|1}}>
(AGMGD_HOME from the environment; refuses to run on a folder that is not a showcase's temporary one)."""
import json
import os
import sqlite3
import sys
import time

home = os.environ.get("AGMGD_HOME", "")
if "agmgd-showcase-" not in home:
    sys.exit("not a showcase data folder: refused")
with open(sys.argv[1], encoding="utf-8") as f:
    plan = json.load(f)
db = sqlite3.connect(os.path.join(home, "data", "sessions.sqlite3"))
now = time.time()
for name, a in plan.items():
    db.execute("UPDATE sessions SET created = ?, last_activity = ?, keep = ?, remote_control = ? WHERE name = ?",
               (now - 3600 * float(a.get("created_h", 0)), now - 3600 * float(a.get("idle_h", 0)),
                int(a.get("keep", 0)), int(a.get("remote", 0)), name))
db.commit()
print("aged", len(plan))
