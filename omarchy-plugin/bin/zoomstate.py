#!/usr/bin/env python3
"""Write watcher state for the omarchy bar widget. One instance only."""
import json, os, re, subprocess, sys, time

BASE = os.path.expanduser("~/openclaw-asr")
CACHE = os.path.expanduser("~/.cache/omarchy-zoom-notes")
STATE = os.path.join(CACHE, "state.json")
PIDF = os.path.join(CACHE, "state.pid")
os.makedirs(CACHE, exist_ok=True)

ACTION = re.compile(
    r"\b(i will|i'll|we will|we'll|we need to|we should|need to|let's|lets|action item|"
    r"follow up|follow-up|can you|could you|please send|will send|next step|todo|"
    r"deadline|by (monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|eod))\b",
    re.I)

def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except Exception:
        return False

if not (len(sys.argv) > 1 and sys.argv[1] == "import"):
    try:
        if alive(int(open(PIDF).read().strip())):
            sys.exit(0)
    except Exception:
        pass
    open(PIDF, "w").write(str(os.getpid()))

def read(name, default=""):
    try:
        return open(os.path.join(BASE, name)).read().strip()
    except Exception:
        return default

def watcher_pid():
    try:
        pid = int(read("watch.pid"))
        return pid if alive(pid) else 0
    except Exception:
        return 0

def newest():
    sdir = os.path.expanduser("~/Documents/Obsidian Vault/3000 - Work Notes/Meetings")
    best, best_m, best_name = "", 0.0, ""
    try:
        names = os.listdir(sdir)
    except Exception:
        return "", "", 0
    for name in names:
        p = os.path.join(sdir, name, "transcript.txt")
        try:
            m = os.path.getmtime(p)
        except Exception:
            continue
        if m > best_m:
            best, best_m, best_name = p, m, name
    return best, best_name, best_m

def live(d):
    words, path, mtime, text, actions, transcribing = 0, "", 0.0, "", [], False
    if not d:
        return words, path, mtime, text, actions, transcribing, []
    try:
        words = int(open(os.path.join(d, ".live_words")).read().strip())
    except Exception:
        words = 0
    transcribing = os.path.exists(os.path.join(d, ".transcribing"))
    path = os.path.join(d, "live.txt")
    try:
        mtime = os.path.getmtime(path)
        with open(path, errors="replace") as fh:
            lines = [l.rstrip("\n") for l in fh]
    except Exception:
        return words, path, mtime, "", [], transcribing, []
    body = [l for l in lines if l.strip()]
    blocks, cur = [], None
    for l in body:
        if l.startswith("##"):
            if cur:
                blocks.append(cur)
            head = l.strip("# ").strip()
            parts = head.split(None, 1)
            cur = {"t": parts[0], "who": parts[1].strip() if len(parts) > 1 else "", "text": ""}
        elif cur is not None:
            cur["text"] = (cur["text"] + " " + l.strip()).strip()
    if cur:
        blocks.append(cur)
    blocks = [b for b in blocks if b["text"]]
    recent = blocks[-3:]
    text = "\n".join((f"{b['who']} " if b['who'] else "") + f"[{b['t']}] {b['text']}" for b in recent)[-2400:]
    seen = set()
    for l in body:
        s = l.strip()
        if not s or s.startswith("#"):
            continue
        if ACTION.search(s):
            k = s.lower()[:60]
            if k in seen:
                continue
            seen.add(k)
            actions.append(s[:180])
    return words, path, mtime, text, actions[-4:], transcribing, recent

MEETINGS_DIR = os.path.expanduser("~/Documents/Obsidian Vault/3000 - Work Notes/Meetings")


SELECTED = os.path.join(CACHE, "selected")


def clean_md(text):
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            text = parts[2]
    out = []
    for line in text.splitlines():
        s = line.rstrip()
        if s.startswith("# "):
            continue
        s = re.sub(r"^#{2,6}\s*", "", s)
        s = s.replace("**", "")
        s = re.sub(r"^- \[ \] ", "\u2610 ", s)
        s = re.sub(r"^- ", "\u2022 ", s)
        s = re.sub(r"^> ", "\u203a ", s)
        out.append(s)
    return "\n".join(out).strip()


def parse_actions(text):
    acts, in_sec = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            in_sec = "action" in line.lower()
            continue
        if in_sec and line.strip().startswith("- [ ]"):
            item = line.strip()[6:].strip()
            if item:
                acts.append(item)
    return acts


def meeting_meta(d, name):
    meta = {}
    try:
        meta = json.load(open(os.path.join(d, "meeting.json")))
    except Exception:
        pass
    return meta.get("title") or "", meta


REAPPLIED = {}


def maybe_reapply():
    """Rebuild the transcript when speaker names in meeting.json change."""
    try:
        sid = open(SELECTED).read().strip()
    except Exception:
        return
    d = os.path.join(MEETINGS_DIR, sid) if sid else ""
    if not os.path.isdir(d):
        return
    try:
        meta = json.load(open(os.path.join(d, "meeting.json")))
    except Exception:
        return
    sig = json.dumps(meta.get("speakers") or {}, sort_keys=True)
    if REAPPLIED.get(sid) == sig:
        return
    if sid in REAPPLIED:
        subprocess.run(["python3", os.path.join(BASE, "relabel.py"), d, "x", "5", "--from-json"],
                       capture_output=True)
        awaiting = os.path.join(d, "AWAITING-NAMES")
        if os.path.exists(awaiting):
            check = subprocess.run(["python3", os.path.join(BASE, "names_pending.py"), d])
            if check.returncode != 0:
                subprocess.run(["bash", os.path.join(BASE, "publish_session.sh"), d], capture_output=True)
                try:
                    os.remove(awaiting)
                except OSError:
                    pass
    REAPPLIED[sid] = sig


def meeting_view():
    try:
        sid = open(SELECTED).read().strip()
    except Exception:
        return {}
    d = os.path.join(MEETINGS_DIR, sid) if sid else ""
    if not sid or not os.path.isdir(d):
        return {}
    title, meta = meeting_meta(d, sid)
    notes, actions, transcript = "", [], ""
    try:
        raw = open(os.path.join(d, "notes.md"), errors="replace").read()
        notes = clean_md(raw)
        actions = parse_actions(raw)
    except Exception:
        pass
    try:
        transcript = clean_md(open(os.path.join(d, "transcript.txt"), errors="replace").read())[:60000]
    except Exception:
        pass
    body = notes or transcript or "No notes or transcript yet for this meeting."
    m = re.match(r"(\d{8})-(\d{6})", sid)
    when = ("%s-%s-%s %s:%s" % (m.group(1)[6:8], m.group(1)[4:6], m.group(1)[0:4],
                               m.group(2)[0:2], m.group(2)[2:4])) if m else sid
    return {
        "id": sid,
        "title": title or (meta.get("session") or "Meeting " + sid),
        "when": when,
        "source": "notes" if notes else "transcript",
        "text": body,
        "has_notes": bool(notes),
        "age_s": int(time.time() - os.path.getmtime(os.path.join(d, "transcript.txt")))
                 if os.path.exists(os.path.join(d, "transcript.txt")) else None,
        "notes": notes,
        "actions": actions,
        "transcript": transcript,
        "meta": os.path.join(d, "meeting.json"),
        "awaiting_names": os.path.exists(os.path.join(d, "AWAITING-NAMES")),
    }


def meetings_list(limit=12):
    out = []
    try:
        names = sorted(os.listdir(MEETINGS_DIR), reverse=True)
    except Exception:
        return out
    for name in names:
        d = os.path.join(MEETINGS_DIR, name)
        if not os.path.isdir(d):
            continue
        m = re.match(r"(\d{8})-(\d{6})", name)
        if not m:
            continue
        day, clock = m.group(1), m.group(2)
        transcript = os.path.join(d, "transcript.txt")
        notes = os.path.join(d, "notes.md")
        words = 0
        for f in (transcript, os.path.join(d, "live.txt")):
            try:
                words = len(open(f, errors="replace").read().split())
                break
            except Exception:
                continue
        title, meta = meeting_meta(d, name)
        out.append({
            "id": name,
            "title": title or "",
            "when": "%s-%s-%s %s:%s" % (day[6:8], day[4:6], day[0:4], clock[0:2], clock[2:4]),
            "words": words,
            "has_notes": os.path.exists(notes),
            "notes": notes if os.path.exists(notes) else "",
            "transcript": transcript if os.path.exists(transcript) else "",
        })
        if len(out) >= limit:
            break
    return out


SUPERVISED = {"watch": 0.0, "ui": 0.0}


def supervise():
    """Restart the watcher (or the page poller) if either died."""
    if os.path.exists(os.path.join(BASE, "watch.disabled")):
        return  # stopped on purpose (zoom-watch.sh stop); only "start" re-arms
    now = time.time()
    if now - SUPERVISED["watch"] > 10:
        SUPERVISED["watch"] = now
        pid = watcher_pid()
        if pid == 0:
            subprocess.run(["bash", os.path.join(BASE, "zoom-watch.sh"), "start"],
                           capture_output=True)
    if now - SUPERVISED["ui"] > 30:
        SUPERVISED["ui"] = now
        alive = False
        try:
            pid = int(open("/tmp/.zoomui.pid").read().strip())
            os.kill(pid, 0)
            alive = True
        except Exception:
            alive = False
        if not alive:
            subprocess.Popen(["python3", os.path.join(BASE, "zoomui.py")],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)


def detector_every(prev, tick):
    if tick % 3:
        return prev
    if os.path.exists(os.path.join(BASE, "watch.disabled")):
        return ""
    try:
        out = subprocess.run(["python3", os.path.join(BASE, "zoommon.py")],
                             capture_output=True, text=True, timeout=6).stdout.strip()
        return out.split("\t")[0] if out else ""
    except Exception:
        return ""

VAULT = os.path.expanduser("~/Documents/Obsidian Vault/3000 - Work Notes/Meetings")
IMPORTED = os.path.join(CACHE, "imported")
REMOTE = "/srv/openclaw-storage/SharedData/Meetings"

def ssh(cmd, timeout=25):
    try:
        return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                               "contabo", cmd], capture_output=True, text=True,
                              timeout=timeout).stdout
    except Exception:
        return ""

def import_notes():
    """Copy finished meeting notes from the server into the Obsidian vault."""
    try:
        os.makedirs(VAULT, exist_ok=True)
        os.makedirs(IMPORTED, exist_ok=True)
    except Exception:
        return
    listing = ssh("ls -1d " + REMOTE + "/*/ 2>/dev/null")
    for path in listing.split():
        name = os.path.basename(path.rstrip("/"))
        if not name or os.path.exists(os.path.join(IMPORTED, name)):
            continue
        md = ssh("cat " + REMOTE + "/" + name + "/notes.md 2>/dev/null")
        if not md.strip():
            continue
        date, title = "unknown", ""
        for line in md.splitlines():
            if date == "unknown" and line.startswith("date:"):
                date = line.split(":", 1)[1].strip() or "unknown"
            if not title and line.startswith("# "):
                title = line[2:].strip()
        safe = "".join("-" if c in '/\\:*?"<>|' else c for c in (title or name))[:90]
        dest = os.path.join(VAULT, name, "notes.md")
        try:
            os.makedirs(os.path.join(VAULT, name), exist_ok=True)
        except Exception:
            pass
        try:
            with open(dest, "w") as fh:
                fh.write(md)
            open(os.path.join(IMPORTED, name), "w").write(dest)
        except Exception:
            continue

if len(sys.argv) > 1 and sys.argv[1] == "import":
    import_notes()
    print("import run complete; markers:", os.listdir(IMPORTED) if os.path.isdir(IMPORTED) else [])
    sys.exit(0)

det, tick = "", 0
while True:
    cur = read("current")
    cur = cur if cur and os.path.isdir(cur) else ""
    lwords, lpath, lmt, ltext, lactions, ltrans, lblocks = live(cur)
    tpath, tname, tmt = newest()
    supervise()
    maybe_reapply()
    det = detector_every(det, tick)
    tick += 1
    if tick % 10 == 0:
        import_notes()
    pid = watcher_pid()
    state = {
        "ts": time.time(),
        "running": pid > 0,
        "pid": pid,
        "capturing": bool(cur),
        "session": os.path.basename(cur) if cur else "",
        "detector": det,
        "force": os.path.exists(os.path.join(BASE, "force-record")),
        "live_words": lwords,
        "live_path": lpath,
        "live_updated": lmt,
        "live_text": ltext,
        "live_blocks": lblocks,
        "actions": lactions,
        "transcribing": ltrans,
        "last_transcript": tpath,
        "last_session": tname,
        "last_transcript_ts": tmt,
        "base": BASE,
        "sessions": os.path.join(BASE, "sessions"),
        "meetings": "/run/media/achagani/SharedData/Meetings",
        "meetings_list": meetings_list(),
        "meeting_view": meeting_view(),
    }
    tmp = STATE + ".%d.tmp" % os.getpid()
    try:
        with open(tmp, "w") as f:
            json.dump(state, f)
        os.replace(tmp, STATE)
    except Exception:
        pass
    time.sleep(1)
