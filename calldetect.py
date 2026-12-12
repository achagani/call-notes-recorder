#!/usr/bin/env python3
"""Detect Zoom, browser and native call apps from the Linux audio graph.

No argument: print '<monitor>\t<reason>' only when a call should record.
--title: print the best available meeting title.
--json: print the current call context instead of the legacy line.
"""
import json, os, re, subprocess, sys, time

BASE = os.path.dirname(os.path.abspath(__file__))
UI_CACHE = "/tmp/.zoomui.json"
LASTGOOD = "/tmp/.zoom_lastgood.json"
CALL_FILE = os.environ.get("CALL_CONTEXT_FILE", "/tmp/.call.json")
STATE_FILE = os.environ.get("CALL_STATE_FILE", "/tmp/.call_state.json")
FORCE = os.path.join(BASE, "force-record")

DEFAULTS = {
    "graph_start_polls": 4, "zoompage_start_polls": 3,
    "ignore_binaries": ["voxtype", "voxtype-audio-bridge", "pipewire", "pulseaudio",
                        "wireplumber", "obs", "audacity", "mpv", "easyeffects", "qs"],
    "browsers": ["chrome", "chromium", "google-chrome", "brave-browser", "brave",
                 "firefox", "zen-browser", "librewolf"],
    "apps": [
        {"name": "zoom", "binaries": ["zoom"], "classes": ["zoom"], "title_any": ["zoom"]},
        {"name": "meet", "binaries": [], "classes": [],
         "title_any": ["meet.google.com", "google meet", "meet – ", "meet - "]},
        {"name": "teams", "binaries": ["teams"], "classes": ["teams"],
         "title_any": ["microsoft teams"]},
        {"name": "discord", "binaries": ["discord"], "classes": ["discord"], "title_any": []},
    ],
}


def config():
    cfg = dict(DEFAULTS)
    try:
        with open(os.path.join(BASE, "config.json")) as fh:
            cfg.update(json.load(fh))
    except Exception:
        pass
    return cfg


def run(args):
    return subprocess.run(args, capture_output=True, text=True, timeout=4).stdout or ""


def atomic_json(path, value):
    tmp = path + ".tmp.%d" % os.getpid()
    with open(tmp, "w") as fh:
        json.dump(value, fh)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        with open(path) as fh:
            return json.load(fh)
    except Exception:
        return default


def parse_streams(text):
    """Return one dict per PulseAudio source-output or sink-input block."""
    streams, current = [], None
    for line in text.splitlines():
        match = re.match(r"^(?:Source Output|Sink Input) #(\d+)\s*$", line)
        if match:
            current = {"index": int(match.group(1)), "binary": "", "pid": ""}
            streams.append(current)
            continue
        if current is None:
            continue
        match = re.match(r'^\s*application\.process\.(binary|id)\s*=\s*"(.*)"\s*$', line)
        if match:
            current["binary" if match.group(1) == "binary" else "pid"] = match.group(2)
    return streams


def browser_family(binary):
    binary = binary.lower()
    if any(x in binary for x in ("chrome", "chromium", "brave")):
        return "chromium"
    if any(x in binary for x in ("firefox", "zen", "librewolf")):
        return "firefox"
    return ""


def window_family(window):
    return browser_family((str(window.get("class") or "") + " " +
                           str(window.get("initialClass") or "")).lower())


def window_text(window):
    return (str(window.get("class") or "") + " " +
            str(window.get("initialClass") or "")).lower()


def matching_windows(binary, windows):
    family = browser_family(binary)
    if not family:
        return []
    result = [w for w in windows if window_family(w) == family]
    if family == "chromium":
        result += [w for w in windows if "app.zoom.us" in window_text(w) and w not in result]
    return result


def app_for_binary(binary, windows, cfg):
    binary = os.path.basename(binary).lower()
    if not binary or binary in {x.lower() for x in cfg["ignore_binaries"]}:
        return ""
    for app in cfg["apps"]:
        if binary in {x.lower() for x in app.get("binaries", [])}:
            return app["name"]
    candidates = matching_windows(binary, windows)
    if browser_family(binary):
        # An explicit call title outranks an idle web-app window. Otherwise an
        # open Zoom page can misclassify a simultaneous Google Meet call.
        # Zoom's generic "zoom" title token is weaker than a named Meet or
        # Teams call title. Evaluate it last.
        titled_apps = sorted(cfg["apps"], key=lambda app: app["name"] == "zoom")
        for app in titled_apps:
            for w in candidates:
                title = str(w.get("title") or "").lower()
                if any(token.lower() in title for token in app.get("title_any", [])):
                    return app["name"]
        for app in cfg["apps"]:
            for w in candidates:
                if any(c in window_text(w) for c in app.get("classes", [])):
                    return app["name"]
        if any("app.zoom.us" in window_text(w) for w in candidates):
            return "zoom"
        return ""
    return "other"


def clean_title(title):
    title = str(title or "").strip().lstrip("✳* ").strip()
    title = re.sub(r"^Meet\s+[–-]\s+", "", title, flags=re.I)
    changed = True
    while changed:
        changed = False
        for suffix in (" - Google Meet", " - Microsoft Teams", " - Zoom",
                       " - Mozilla Firefox", " - Google Chrome", " - Chromium"):
            if title.lower().endswith(suffix.lower()):
                title = title[:-len(suffix)].strip()
                changed = True
    return title


def title_for_app(app, windows, cfg, binary="", zoom_title=""):
    if zoom_title:
        return clean_title(zoom_title)
    candidates = matching_windows(binary, windows) if binary else windows
    app_cfg = next((a for a in cfg["apps"] if a["name"] == app), {})
    matches = []
    for w in candidates:
        title = str(w.get("title") or "")
        lower = title.lower()
        for token in app_cfg.get("title_any", []):
            if token.lower() not in lower:
                continue
            score = 10
            if app == "meet":
                if "meet.google.com" in lower or re.match(r"^meet\s+[-–]\s+", lower):
                    score = 100
            matches.append((score, title))
            break
    if matches:
        return clean_title(max(matches, key=lambda item: item[0])[1])
    for w in candidates:
        if str(w.get("title") or "").strip():
            return clean_title(w["title"])
    return ""


def zoompage_state():
    state = read_json(UI_CACHE, {})
    try:
        fresh = time.time() - os.path.getmtime(UI_CACHE) < 8.0
    except OSError:
        fresh = False
    if fresh and state.get("in_call") and not state.get("error"):
        atomic_json(LASTGOOD, state)
        return state
    if fresh and not state.get("error"):
        return state
    last = read_json(LASTGOOD, {})
    if last.get("in_call") and time.time() - last.get("ts", 0) < 45:
        last["stale"] = True
        return last
    return state if fresh else {}


def update_counts(state, eligible, key):
    counts = state.setdefault("counts", {})
    counts[key] = counts.get(key, 0) + 1
    return counts[key]


def detect():
    cfg = config()
    state = read_json(STATE_FILE, {})
    now = time.time()
    windows = json.loads(run(["hyprctl", "clients", "-j"]) or "[]")
    mic = parse_streams(run(["pactl", "list", "source-outputs"]))
    play = parse_streams(run(["pactl", "list", "sink-inputs"]))
    default_sink = run(["pactl", "get-default-sink"]).strip()
    source = run(["pactl", "get-default-source"]).strip()
    monitor = default_sink + ".monitor" if default_sink else ""
    by_binary = {}
    for stream in mic:
        row = by_binary.setdefault(stream["binary"], {"binary": stream["binary"], "pid": stream["pid"]})
        row["mic"] = True
    for stream in play:
        row = by_binary.setdefault(stream["binary"], {"binary": stream["binary"], "pid": stream["pid"]})
        row["play"] = True
    for row in by_binary.values():
        row.setdefault("mic", False)
        row.setdefault("play", False)
    stream_state = {name: {"mic": row["mic"], "play": row["play"], "pid": row["pid"]}
                    for name, row in by_binary.items()}
    ui = zoompage_state()
    adapter = ui.get("in_call") if isinstance(ui.get("in_call"), bool) else None
    context = {"ts": now, "call": False, "app": "", "reason": "", "title": "",
               "monitor": monitor, "source": source, "binary": "", "pid": "",
               "mic": False, "play": False, "adapter_in_call": adapter,
               "streams": stream_state}
    if os.path.exists(FORCE):
        state["counts"] = {}
        context.update(call=True, app="manual", reason="manual")
    else:
        eligible = set()
        zoom_count = 0
        if adapter:
            eligible.add("zoompage")
            zoom_count = update_counts(state, eligible, "zoompage")
        else:
            state.setdefault("counts", {}).pop("zoompage", None)
        if adapter and zoom_count >= int(cfg["zoompage_start_polls"]):
            context.update(call=True, app="zoom", reason="zoompage")
        if not context["call"]:
            candidates = []
            for binary, row in sorted(by_binary.items()):
                if not (row["mic"] and row["play"]):
                    continue
                app = app_for_binary(binary, windows, cfg)
                if not app or (app == "zoom" and adapter is False):
                    continue
                key = "graph:" + binary
                eligible.add(key)
                count = update_counts(state, eligible, key)
                candidates.append((count, binary, app, row))
            candidates.sort(key=lambda item: (-item[0], item[1]))
            for count, binary, app, row in candidates:
                if count >= int(cfg["graph_start_polls"]):
                    context.update(call=True, app=app, reason="graph", binary=binary,
                                   pid=row["pid"])
                    break
        for key in list(state.get("counts", {})):
            if key not in eligible:
                state["counts"].pop(key, None)
    if context["reason"] == "zoompage":
        zoom_binaries = [b for b in by_binary if app_for_binary(b, windows, cfg) == "zoom"]
        if len(zoom_binaries) == 1:
            context["binary"] = zoom_binaries[0]
            context["pid"] = by_binary[zoom_binaries[0]]["pid"]
    if not context["binary"] and state.get("last_binary") and now - state.get("last_ts", 0) < 120:
        context["binary"] = state["last_binary"]
    binary = context["binary"]
    if binary in by_binary:
        context["mic"] = by_binary[binary]["mic"]
        context["play"] = by_binary[binary]["play"]
        if not context["pid"]:
            context["pid"] = by_binary[binary]["pid"]
    if context["call"] and binary:
        state["last_binary"], state["last_ts"] = binary, now
    if context["app"]:
        zoom_title = str(ui.get("title") or "") if context["app"] == "zoom" else ""
        context["title"] = title_for_app(context["app"], windows, cfg, binary, zoom_title)
    state["ts"] = now
    atomic_json(STATE_FILE, state)
    atomic_json(CALL_FILE, context)
    return context


def main():
    cfg = config()
    if "--title" in sys.argv:
        windows = json.loads(run(["hyprctl", "clients", "-j"]) or "[]")
        ui = zoompage_state()
        if ui.get("title"):
            print(clean_title(ui["title"]))
            return
        for app in cfg["apps"]:
            title = title_for_app(app["name"], windows, cfg)
            if title:
                print(title)
                return
        print("")
        return
    try:
        context = detect()
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
        context = {"ts": time.time(), "call": False, "app": "", "reason": "", "title": "",
                   "monitor": "", "source": "", "binary": "", "pid": "",
                   "mic": False, "play": False, "adapter_in_call": None,
                   "error": str(exc)[:160]}
        try:
            atomic_json(CALL_FILE, context)
        except OSError:
            pass
        print(str(exc), file=sys.stderr)
        raise SystemExit(1)
    if "--json" in sys.argv:
        print(json.dumps(context))
    elif context["call"] and context["monitor"]:
        print(context["monitor"] + "\t" + context["reason"])


if __name__ == "__main__":
    main()
