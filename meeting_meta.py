#!/usr/bin/env python3
"""Record the Zoom meeting title next to a session. usage: meeting_meta.py <dir> <title>"""
import json, os, sys, time

if len(sys.argv) < 3:
    raise SystemExit(__doc__)
d, title = sys.argv[1], (sys.argv[2] or "").strip()
path = os.path.join(d, "meeting.json")
try:
    old = json.load(open(path))
except Exception:
    old = {}
title = title or old.get("title", "")
data = dict(old)
data.update({
    "title": title,
    "session": os.path.basename(d),
    "started": old.get("started") or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
})
tmp = path + ".tmp"
open(tmp, "w").write(json.dumps(data, indent=2))
os.replace(tmp, path)
print(data["title"])
