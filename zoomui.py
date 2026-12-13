#!/usr/bin/env python3
"""Zoom page poller with prompt-free preflight and a persistent on-demand CDP socket.

Hyprland window discovery finds Zoom without opening DevTools.
A WebSocket exists only while a Zoom window exists. Reconnects use capped backoff.
"""
import json, os, re, subprocess, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from zoomcalls import EVAL as DEFAULT_EVAL, PORT_FILE, WS  # noqa: E402

BASE = os.path.dirname(os.path.abspath(__file__))
EVAL_FILE = os.path.join(BASE, "zoom_eval.js")
CACHE = "/tmp/.zoomui.json"
PIDF = "/tmp/.zoomui.pid"
CONNECTION_LOG = os.path.join(BASE, "connections.log")
PAGE_GRACE_SECONDS = 10
MAX_RETRY_SECONDS = 60


def current_eval():
    try:
        with open(EVAL_FILE) as fh:
            text = fh.read().strip()
        if text:
            return text
    except Exception:
        pass
    return DEFAULT_EVAL


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False


def log_event(event, **fields):
    row = {"ts": time.time(), "event": event, **fields}
    try:
        with open(CONNECTION_LOG, "a") as fh:
            fh.write(json.dumps(row) + "\n")
    except Exception:
        pass


def write(state):
    state["ts"] = time.time()
    tmp = CACHE + ".tmp"
    try:
        with open(tmp, "w") as fh:
            fh.write(json.dumps(state))
        os.replace(tmp, CACHE)
    except Exception:
        pass


def zoom_window_present():
    """Prompt-free preflight using the compositor, not the CDP socket."""
    out = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True,
                         text=True, timeout=2).stdout or "[]"
    for window in json.loads(out):
        classes = (str(window.get("class") or "") + " " +
                   str(window.get("initialClass") or "")).lower()
        if "zoom" in classes:
            return True
    return False


class Client:
    def __init__(self):
        self.ws = None
        self.sids = {}
        self.n = 0
        self.retry_after = 0.0
        self.retry_delay = 1.0
        self.browser_id = ""
        self.connects = 0
        self.disconnects = 0
        self.last_live = 0.0
        self.last_error = ""

    def stats(self):
        return {"connected": self.ws is not None, "browser_id": self.browser_id,
                "connects": self.connects, "disconnects": self.disconnects,
                "retry_after": self.retry_after, "last_error": self.last_error}

    def next_id(self):
        self.n += 1
        return self.n

    def connect(self):
        with open(PORT_FILE) as fh:
            port = int(fh.readline().strip())
            path = fh.readline().strip()
        changed = bool(self.browser_id and self.browser_id != path)
        self.ws = WS("127.0.0.1", port, path)
        self.sids = {}
        self.connects += 1
        self.retry_after = 0.0
        self.retry_delay = 1.0
        self.last_error = ""
        if changed:
            log_event("browser-identity-changed", previous=self.browser_id, current=path)
        self.browser_id = path
        log_event("connect", browser_id=path, connects=self.connects)

    def close(self, reason="closed"):
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass
            self.disconnects += 1
            log_event("disconnect", reason=reason, browser_id=self.browser_id,
                      disconnects=self.disconnects)
        self.ws = None
        self.sids = {}

    def fail(self, exc):
        self.last_error = str(exc)[:160]
        self.close("error")
        now = time.time()
        self.retry_after = now + self.retry_delay
        log_event("retry-scheduled", delay=self.retry_delay, error=self.last_error)
        self.retry_delay = min(MAX_RETRY_SECONDS, self.retry_delay * 2)

    def tabs(self):
        targets = self.ws.call(self.next_id(), "Target.getTargets")["result"]["targetInfos"]
        pages = [t for t in targets if t.get("type") == "page"
                 and "app.zoom.us" in (t.get("url") or "")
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
        now = time.time()
        if not zoom_window_present():
            if self.ws and now - self.last_live >= PAGE_GRACE_SECONDS:
                self.close("no-zoom-window")
            return {"in_call": False, "names": [], "url": "", "tabs": 0,
                    "cdp": self.stats()}
        self.last_live = now
        if self.ws is None:
            if now < self.retry_after:
                return {"in_call": None, "error": "CDP reconnect in %ds" % max(1, int(self.retry_after - now)),
                        "names": [], "tabs": 0, "cdp": self.stats()}
            self.connect()
        pages = self.tabs()
        if not pages:
            return {"in_call": False, "names": [], "url": "", "tabs": 0,
                    "cdp": self.stats()}
        best = {"in_call": False, "names": [], "url": pages[0].get("url", ""), "tabs": len(pages)}
        for target in pages:
            try:
                sid = self.session_for(target)
                res = self.ws.call(self.next_id(), "Runtime.evaluate",
                                   {"expression": current_eval(), "returnByValue": True,
                                    "awaitPromise": True}, sid)
            except Exception:
                self.sids.pop(target["targetId"], None)
                raise
            val = res.get("result", {}).get("result", {}).get("value")
            if isinstance(val, str):
                try:
                    val = json.loads(val)
                except Exception:
                    continue
            if not isinstance(val, dict):
                continue
            state = {"ui": val, "in_call": bool(val.get("inCall")),
                     "ended": bool(val.get("ended")),
                     "leave_visible": bool(val.get("leaveVisible")),
                     "names": val.get("names") or [], "count": val.get("count") or 0,
                     "speaking": val.get("speaking") or "", "host_row": val.get("hostRow"),
                     "pane_classes": val.get("paneClasses") or [],
                     "label_count": val.get("labelCount") or 0,
                     "labels": val.get("labels") or [], "muted": val.get("muted"),
                     "title": val.get("title", ""), "snippet": val.get("snippet", ""),
                     "url": target.get("url", ""), "tabs": len(pages),
                     "cdp": self.stats()}
            if state["in_call"]:
                return state
            if state["names"] and not best["names"]:
                best = state
        best["cdp"] = self.stats()
        return best


def main():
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

    client = Client()
    while True:
        try:
            write(client.evaluate())
        except Exception as exc:
            client.fail(exc)
            write({"in_call": None, "error": str(exc)[:120], "cdp": client.stats()})
            time.sleep(2)
        time.sleep(2)

if __name__ == "__main__":
    main()
