#!/usr/bin/env python3
"""Streaming ASR: audio lives in a temp dir, text lands in the meeting folder.

usage: asr_stream.py <text-dir> <audio-dir> [--final]
Audio segments are deleted as soon as they are transcribed.
"""
import glob, os, re, shutil, subprocess, sys, time

BASE = os.path.expanduser("~/openclaw-asr")
WHISPER = os.path.join(BASE, "build/bin/whisper-cli")
MODEL = os.path.join(BASE, "ggml-small.en.bin")
CURRENT = os.path.join(BASE, "current")
SEG = int(os.environ.get("SEG_SECONDS", "5"))
MIN_WORDS = 3
THREADS = int(os.environ.get("THREADS", "8"))
CHANNELS = ((0, "Others"), (1, os.environ.get("ME_NAME", "Aslam")))


def log(d, msg):
    try:
        with open(os.path.join(d, ".asr.log"), "a") as fh:
            fh.write("%s %s\n" % (time.strftime("%F %T"), msg))
    except Exception:
        pass


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True)


def seg_path(audio, i):
    return os.path.join(audio, "seg-%03d.wav" % i)


def build_input(audio, i, ch, out):
    cur = seg_path(audio, i)
    prev = seg_path(audio, i - 1)
    if i > 0 and os.path.exists(prev):
        fc = ("[0:a]pan=mono|c0=c{ch}[a];[1:a]pan=mono|c0=c{ch}[b];"
              "[a][b]concat=n=2:v=0:a=1[o]").format(ch=ch)
        r = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                 "-sseof", "-1.5", "-i", prev, "-i", cur,
                 "-filter_complex", fc, "-map", "[o]", "-ar", "16000", out])
    else:
        r = run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", cur,
                 "-af", "pan=mono|c0=c%d" % ch, "-ar", "16000", out])
    return r.returncode == 0


def transcribe(path):
    base = path[:-4]
    run([WHISPER, "-m", MODEL, "-f", path, "-l", "en", "-t", str(THREADS),
         "-otxt", "-of", base, "-np"])
    txt = ""
    if os.path.exists(base + ".txt"):
        txt = " ".join(l.strip() for l in open(base + ".txt", errors="replace") if l.strip())
        os.remove(base + ".txt")
    return txt


def norm(t):
    return re.findall(r"[a-z0-9']+", t.lower())


def strip_overlap(text, prev_words, max_k=8):
    words = text.split()
    n = norm(text)
    if not prev_words or not n:
        return text
    for k in range(min(max_k, len(n), len(prev_words)), 1, -1):
        if norm(" ".join(words[:k])) == prev_words[-k:]:
            return " ".join(words[k:])
    return text


STOP = {"video", "mute", "unmute", "participants", "chat", "share", "react", "more",
        "end", "host tools", "view", "information", "screen", "view options", "as"}


def roster(out_dir, seg_index):
    """Snapshot the live roster and who is speaking, once per transcribed segment."""
    try:
        meta = json.load(open(os.path.join(out_dir, "meeting.json")))
    except Exception:
        meta = {}
    if meta.get("app", "zoom") != "zoom":
        return
    try:
        cache = json.load(open("/tmp/.zoomui.json"))
    except Exception:
        return
    if not cache.get("in_call") or time.time() - cache.get("ts", 0) > 8:
        return
    ui = cache.get("ui") or {}
    names = [n for n in (ui.get("tileNames") or [])
             if n and n.strip().lower() not in STOP and len(n.strip()) > 1]
    count = ui.get("count") or 0
    speaking = (ui.get("speaking") or "").strip()
    if not names and not count and not speaking:
        return
    entry = {"seg": seg_index, "ts": int(time.time()), "count": count,
             "names": names, "speaking": speaking}
    path = os.path.join(out_dir, "participants.jsonl")
    last = None
    try:
        with open(path) as fh:
            for line in fh:
                last = line
        last = json.loads(last) if last else None
    except Exception:
        last = None
    changed = not last or last.get("names") != names or last.get("speaking") != speaking
    try:
        if changed:
            with open(path, "a") as fh:
                fh.write(json.dumps(entry) + "\n")
        body = "%d in call\n" % count + "\n".join("- " + n for n in names)
        if speaking:
            body += "\nspeaking: " + speaking
        open(os.path.join(out_dir, "participants.txt"), "w").write(body + "\n")
    except Exception:
        pass


def process(out_dir, audio, i, state):
    seg = seg_path(audio, i)
    if not os.path.exists(seg):
        return
    stamp = os.path.join(out_dir, ".done-%d" % i)
    if os.path.exists(stamp):
        return
    off = i * SEG
    roster(out_dir, i)
    open(os.path.join(out_dir, ".transcribing"), "w").close()
    produced = False
    for ch, who in CHANNELS:
        tmp = os.path.join(audio, ".ch%d.wav" % ch)
        if not build_input(audio, i, ch, tmp):
            log(out_dir, "seg %d ch%d: build failed" % (i, ch))
            continue
        text = transcribe(tmp)
        if ch == 0:
            keep = os.path.join(audio, "keep-%03d.wav" % i)
            run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", seg_path(audio, i),
                 "-af", "pan=mono|c0=c0", "-ar", "16000", keep])
        try:
            os.remove(tmp)
        except OSError:
            pass
        if len(norm(text)) < MIN_WORDS:
            continue
        text = strip_overlap(text, state.get(ch, []))
        if not norm(text):
            continue
        with open(os.path.join(out_dir, "live.txt"), "a") as fh:
            fh.write("\n## [%02d:%02d] %s\n%s\n" % (off // 60, off % 60, who, text))
        state[ch] = norm(text)
        open(os.path.join(out_dir, ".last_speech"), "w").write(str(int(time.time())))
        produced = True
    try:
        os.remove(os.path.join(out_dir, ".transcribing"))
    except OSError:
        pass
    open(stamp, "w").close()
    if produced:
        words = len(open(os.path.join(out_dir, "live.txt")).read().split())
        with open(os.path.join(out_dir, ".live_words"), "w") as fh:
            fh.write(str(words))
    for p in (seg, seg_path(audio, i - 1)):
        try:
            os.remove(p)
        except OSError:
            pass


def indices(audio):
    return sorted(int(re.search(r"(\d+)", os.path.basename(p)).group(1))
                  for p in glob.glob(os.path.join(audio, "seg-*.wav")))


def watch(out_dir, audio, once=False):
    state = {}
    while True:
        idx = indices(audio)
        for i in idx[:-1] if idx else []:
            process(out_dir, audio, i, state)
        cur = ""
        try:
            cur = open(CURRENT).read().strip()
        except OSError:
            pass
        if once or (cur and cur != out_dir):
            for i in indices(audio):
                process(out_dir, audio, i, state)
            return
        time.sleep(0.4)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: asr_stream.py <text-dir> <audio-dir> [--final]")
        sys.exit(1)
    watch(sys.argv[1], sys.argv[2], once="--final" in sys.argv)
