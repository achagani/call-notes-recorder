#!/usr/bin/env python3
"""Persistent short-capture backoff. record START END REASON | allowed | status"""
import json, os, sys, time
from cfg import load

BASE = os.path.dirname(os.path.abspath(__file__))
FILE = os.environ.get("BACKOFF_FILE", "/tmp/.call_backoff.json")


def state():
    try:
        with open(FILE) as fh:
            return json.load(fh)
    except Exception:
        return {"failures": 0, "block_until": 0}


def save(value):
    tmp = FILE + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(value, fh)
    os.replace(tmp, FILE)


def record(started, ended, reason):
    cfg = load()
    value = state()
    short = ended - started < int(cfg.get("short_session_seconds", 15))
    failed = short and reason in ("capture_failed", "device_changed")
    value["failures"] = value.get("failures", 0) + 1 if failed else 0
    if value["failures"] >= int(cfg.get("fail_limit", 3)):
        value["block_until"] = time.time() + int(cfg.get("fail_block_seconds", 600))
        value["failures"] = 0
    save(value)
    return value


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action == "record":
        print(json.dumps(record(float(sys.argv[2]), float(sys.argv[3]), sys.argv[4])))
    elif action == "allowed":
        remaining = state().get("block_until", 0) - time.time()
        print(max(0, int(remaining)))
        sys.exit(1 if remaining > 0 else 0)
    else:
        print(json.dumps(state()))
