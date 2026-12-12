#!/usr/bin/env python3
"""Ask Chrome, via DevTools, whether a Zoom web meeting is in progress.

Prints JSON: {"in_call": bool, "names": [...], "muted": bool|null, "url": "..."}
Exit 0 with in_call false when no Zoom tab is open.
"""
import base64, json, os, socket, struct, sys

PORT_FILE = os.path.expanduser("~/.config/google-chrome/DevToolsActivePort")


class WS:
    def __init__(self, host, port, path):
        self.s = socket.create_connection((host, port), timeout=6)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n"
               "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
               "Sec-WebSocket-Version: 13\r\n\r\n") % (path, host, port, key)
        self.s.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.s.recv(4096)
            if not chunk:
                raise RuntimeError("handshake closed")
            buf += chunk
        if b" 101 " not in buf.split(b"\r\n")[0]:
            raise RuntimeError("handshake refused")

    def send(self, obj):
        data = json.dumps(obj).encode()
        header = bytearray([0x81])
        n = len(data)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126); header += struct.pack(">H", n)
        else:
            header.append(0x80 | 127); header += struct.pack(">Q", n)
        mask = os.urandom(4)
        header += mask
        self.s.sendall(bytes(header) + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.s.recv(n - len(buf))
            if not chunk:
                raise RuntimeError("closed")
            buf += chunk
        return buf

    def recv(self):
        b1, b2 = self._read(2)
        ln = b2 & 0x7F
        if ln == 126:
            ln = struct.unpack(">H", self._read(2))[0]
        elif ln == 127:
            ln = struct.unpack(">Q", self._read(8))[0]
        data = self._read(ln)
        if b1 & 0x0F == 0x8:
            raise RuntimeError("close frame")
        return json.loads(data)

    def call(self, msg_id, method, params=None, session=None):
        payload = {"id": msg_id, "method": method, "params": params or {}}
        if session:
            payload["sessionId"] = session
        self.send(payload)
        while True:
            m = self.recv()
            if m.get("id") == msg_id:
                return m

    def close(self):
        try:
            self.s.close()
        except Exception:
            pass


EVAL = """JSON.stringify((function(){
  var nodes = [];
  function walk(root){
    if (!root) return;
    var els = root.querySelectorAll ? root.querySelectorAll('*') : [];
    for (var i=0;i<els.length;i++){
      var e = els[i];
      nodes.push(e);
      if (e.shadowRoot) walk(e.shadowRoot);
    }
  }
  walk(document);
  var labels = nodes.map(function(e){
    return e.getAttribute && (e.getAttribute('aria-label') || e.getAttribute('data-testid') || '');
  }).filter(Boolean);
  function vis(e){
    if (!e.getBoundingClientRect) return false;
    var r = e.getBoundingClientRect();
    return r.width > 2 && r.height > 2;
  }
  var leaveBtn = nodes.filter(function(e){
    var l = (e.getAttribute && (e.getAttribute('aria-label')||'')) || '';
    return /leave/i.test(l) && vis(e);
  }).length > 0;
  var muteBtn = labels.some(function(l){ return /^(mute|unmute)$/i.test(l); });
  var body = (document.body && document.body.innerText || '').slice(0, 4000);
  var ended = /meeting has ended|you left the meeting|rejoin|meeting is over/i.test(body);
  var names = labels.filter(function(l){ return /^participant|^participants/i.test(l) === false && false; });
  var participantNames = nodes.map(function(e){
      var c = (e.className && e.className.toString) ? e.className.toString() : '';
      return /participant/i.test(c) ? (e.textContent||'').trim().slice(0,40) : '';
    }).filter(Boolean).slice(0, 20);
  return {inCall: (leaveBtn || muteBtn) && !ended, ended: ended,
          leaveVisible: leaveBtn, muted: labels.some(function(l){return /^unmute$/i.test(l);}),
          labelCount: labels.length, labels: labels.slice(0, 25),
          names: participantNames, title: document.title, snippet: body.slice(0, 120)};
})())"""


def eval_mode(expr):
    with open(PORT_FILE) as fh:
        port = int(fh.readline().strip()); path = fh.readline().strip()
    ws = WS("127.0.0.1", port, path)
    try:
        targets = ws.call(1, "Target.getTargets").get("result", {}).get("targetInfos", [])
        pages = [t for t in targets if t.get("type") == "page" and "app.zoom.us" in (t.get("url") or "")]
        if not pages:
            print("[]"); return
        sid = ws.call(2, "Target.attachToTarget", {"targetId": pages[0]["targetId"], "flatten": True})["result"]["sessionId"]
        res = ws.call(3, "Runtime.evaluate", {"expression": expr, "returnByValue": True}, sid)
        print(res.get("result", {}).get("result", {}).get("value"))
    finally:
        ws.close()


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--eval":
        eval_mode(sys.argv[2]); return
    out = {"in_call": False, "names": [], "muted": None, "url": "", "error": ""}
    try:
        with open(PORT_FILE) as fh:
            port = int(fh.readline().strip())
            path = fh.readline().strip()
    except Exception as exc:
        out["error"] = "no devtools port: %s" % exc
        print(json.dumps(out))
        return
    try:
        ws = WS("127.0.0.1", port, path)
    except Exception as exc:
        out["error"] = "connect: %s" % exc
        print(json.dumps(out))
        return
    try:
        targets = ws.call(1, "Target.getTargets").get("result", {}).get("targetInfos", [])
        pages = [t for t in targets
                 if t.get("type") == "page"
                 and "app.zoom.us" in (t.get("url") or "")
                 and "service-worker" not in (t.get("url") or "")]
        import re as _re
        live = [t for t in pages if _re.search(r"/wc/\d+/(start|join)", t.get("url") or "")]
        zoom = live or pages
        if not zoom:
            print(json.dumps(out))
            return
        target = zoom[0]
        out["url"] = target.get("url", "")
        att = ws.call(2, "Target.attachToTarget", {"targetId": target["targetId"], "flatten": True})
        sid = att.get("result", {}).get("sessionId")
        if not sid:
            out["error"] = "attach failed"
            print(json.dumps(out))
            return
        res = ws.call(3, "Runtime.evaluate",
                      {"expression": EVAL, "returnByValue": True, "awaitPromise": True}, sid)
        val = res.get("result", {}).get("result", {}).get("value")
        if isinstance(val, str):
            val = json.loads(val)
        if isinstance(val, dict):
            out["in_call"] = bool(val.get("inCall"))
            out["names"] = val.get("names") or []
            out["muted"] = val.get("muted")
    except Exception as exc:
        out["error"] = str(exc)
    finally:
        ws.close()
    print(json.dumps(out))


if __name__ == "__main__":
    main()
