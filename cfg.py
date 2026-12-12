#!/usr/bin/env python3
"""Read one key from the recorder config. usage: cfg.py <key> [default]"""
import json, os, sys

BASE = os.path.dirname(os.path.abspath(__file__))

def load():
    try:
        with open(os.path.join(BASE, "config.json")) as fh:
            return json.load(fh)
    except Exception:
        return {}

def default_value(text):
    try:
        return json.loads(text)
    except Exception:
        return text

if __name__ == "__main__":
    default = default_value(sys.argv[2]) if len(sys.argv) > 2 else None
    value = load().get(sys.argv[1], default)
    print(value if isinstance(value, str) else json.dumps(value))
