#!/usr/bin/env python3
"""One persistent DevTools connection; writes /tmp/.zoomui.json every 2 s.

Chrome asks "Allow remote debugging?" per connection, so the socket is kept
open and reused. Reconnects only when the socket actually breaks.
"""
import json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zoomcalls import EVAL as DEFAULT_EVAL, PORT_FILE, WS  # noqa: E402

EVAL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zoom_eval.js")


def current_eval():
    try:
        text = open(EVAL_FILE).read().strip()
        if text:
            return text
    except Exception:
        pass
    return DEFAULT_EVAL

CACHE = "/tmp/.zoomui.json"
PIDF = "/tmp/.zoomui.pid"


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


if len(sys.argv) > 1 and sys.argv[1] == "stop":
    try:
        os.kill(int(open(PIDF).read().strip()), 15)
    except Exception:
        pass
    raise SystemExit(0)

try:
    if alive(int(open(PIDF).read().strip())):
        raise SystemExit(0)
except Exception:
    pass
open(PIDF, "w").write(str(os.getpid()))


def write(state):
    state["ts"] = time.time()
    tmp = CACHE + ".tmp"
    try:
        open(tmp, "w").write(json.dumps(state))
        os.replace(tmp, CACHE)
    except Exception:
        pass


class Client:
    def __init__(self):
        self.ws = None
        self.sid = None
        self.target = None
        self.sids = {}
        self.sids = {}
        self.n = 0

    def next_id(self):
        self.n += 1
        return self.n

    def connect(self):
        with open(PORT_FILE) as fh:
            port = int(fh.readline().strip())
            path = fh.readline().strip()
        self.ws = WS("127.0.0.1", port, path)
        self.sid = None
        self.target = None
        self.sids = {}

    def close(self):
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass
        self.ws = None
        self.sid = None
        self.target = None
        self.sids = {}

    def tabs(self):
        if self.ws is None:
            self.connect()
        targets = self.ws.call(self.next_id(), "Target.getTargets")["result"]["targetInfos"]
        pages = [t for t in targets
                 if t.get("type") == "page" and "app.zoom.us" in (t.get("url") or "")
                 and "service-worker" not in (t.get("url") or "")]
        live = [t for t in pages if re.search(r"/wc/\d+/(start|join)", t.get("url") or "")]
        return (live + [t for t in pages if t not in live])[:12]

    def session_for(self, target):
        tid = target["targetId"]
        sid = self.sids.get(tid)
        if sid is None:
            sid = self.ws.call(self.next_id(), "Target.attachToTarget",
                               {"targetId": tid, "flatten": True})["result"]["sessionId"]
            self.sids[tid] = sid
        return sid

    def evaluate(self):
        pages = self.tabs()
        if not pages:
            return {"in_call": False, "names": [], "url": "", "tabs": 0}
        best = {"in_call": False, "names": [], "url": pages[0].get("url", ""), "tabs": len(pages)}
        for target in pages:
            try:
                sid = self.session_for(target)
                res = self.ws.call(self.next_id(), "Runtime.evaluate",
                                   {"expression": current_eval(), "returnByValue": True,
                                    "awaitPromise": True}, sid)
            except Exception:
                self.sids.pop(target["targetId"], None)
                continue
            val = res.get("result", {}).get("result", {}).get("value")
            if isinstance(val, str):
                try:
                    val = json.loads(val)
                except Exception:
                    continue
            if not isinstance(val, dict):
                continue
            state = {"ui": val,
                     "in_call": bool(val.get("inCall")),
                     "ended": bool(val.get("ended")),
                     "leave_visible": bool(val.get("leaveVisible")),
                     "names": val.get("names") or [],
                     "count": val.get("count") or 0,
                     "speaking": val.get("speaking") or "",
                     "host_row": val.get("hostRow"),
                     "pane_classes": val.get("paneClasses") or [],
                     "label_count": val.get("labelCount") or 0,
                     "labels": val.get("labels") or [],
                     "muted": val.get("muted"),
                     "title": val.get("title", ""),
                     "snippet": val.get("snippet", ""),
                     "url": target.get("url", ""),
                     "tabs": len(pages)}
            if state["in_call"]:
                return state
            if state["names"] and not best["names"]:
                best = state
        return best


client = Client()
while True:
    try:
        write(client.evaluate())
    except Exception as exc:
        client.close()
        write({"in_call": None, "error": str(exc)[:120]})
        time.sleep(2)
    time.sleep(2)
