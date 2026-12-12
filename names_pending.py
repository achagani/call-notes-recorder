#!/usr/bin/env python3
"""Exit 0 when a meeting still has unnamed speakers. usage: names_pending.py <dir>"""
import json, os, sys

d = sys.argv[1] if len(sys.argv) > 1 else ""
try:
    meta = json.load(open(os.path.join(d, "meeting.json")))
except Exception:
    sys.exit(1)
speakers = meta.get("speakers") or {}
unnamed = [k for k, v in speakers.items() if not str(v).strip()]
sys.exit(0 if unnamed else 1)
