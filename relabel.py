#!/usr/bin/env python3
"""Relabel the final transcript with per-speaker names (remote participants).

usage: relabel.py <session-dir> <sys-session.wav> <seg-seconds>
"""
import json, os, re, subprocess, sys

BASE = os.path.dirname(os.path.abspath(__file__))
PY = os.path.join(BASE, ".venv-diar/bin/python")
DIAR = os.path.join(BASE, "diarize.py")


def diarize(wav):
    r = subprocess.run([PY, DIAR, wav, "--json"], capture_output=True, text=True)
    if r.returncode != 0:
        return []
    try:
        return json.loads(r.stdout or "[]")
    except Exception:
        return []


def parse_blocks(path):
    blocks, cur = [], None
    if not os.path.exists(path):
        return blocks
    for line in open(path, errors="replace"):
        if line.startswith("##"):
            if cur:
                blocks.append(cur)
            m = re.match(r"## \[(\d+):(\d+)\]\s*(.*)$", line.strip())
            cur = None
            if m:
                cur = {"start": int(m.group(1)) * 60 + int(m.group(2)),
                       "who": (m.group(3) or "").strip(), "text": ""}
        elif cur is not None:
            cur["text"] = (cur["text"] + " " + line.strip()).strip()
    if cur:
        blocks.append(cur)
    return [b for b in blocks if b["text"]]


def ui_votes(d, seg):
    """seg index -> who the Zoom UI showed as active speaker."""
    votes = {}
    try:
        for line in open(os.path.join(d, "participants.jsonl"), errors="replace"):
            row = json.loads(line)
            sp = (row.get("speaking") or "").strip()
            if sp and sp.lower() not in ("", "you"):
                votes[int(row.get("seg", -1))] = sp
    except Exception:
        pass
    return votes


def names_map(d):
    try:
        m = json.load(open(os.path.join(d, "meeting.json")))
        return {str(k): v for k, v in (m.get("speakers") or {}).items() if v}
    except Exception:
        return {}


def apply_names(d, rows, blocks, seg):
    order, out = {}, []
    votes_by_seg = ui_votes(d, seg)
    cluster_votes = {}
    names = names_map(d)
    for b in blocks:
        who = b["who"]
        if who and who != os.environ.get("ME_NAME", "Aslam") and rows:
            lo, hi = b["start"], b["start"] + seg
            score = {}
            for r in rows:
                ov = min(hi, r["end"]) - max(lo, r["start"])
                if ov > 0:
                    score[r["speaker"]] = score.get(r["speaker"], 0) + ov
            if score:
                best = max(score, key=score.get)
                order.setdefault(best, len(order) + 1)
                name = votes_by_seg.get(b["start"] // seg, "")
                if name:
                    cluster_votes.setdefault(best, {}).setdefault(name, 0)
                    cluster_votes[best][name] += 1
                who = (names.get(str(order[best]))
                       or (max(cluster_votes.get(best, {}), key=cluster_votes[best].get)
                           if cluster_votes.get(best) and max(cluster_votes[best].values()) >= 2 else "")
                       or "Speaker %d" % order[best])
            else:
                who = "Others"
        out.append((who, b["start"], b["text"]))
    return out, order


def main():
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    if "--from-json" in sys.argv:
        d, seg = sys.argv[1], int(sys.argv[3])
        rows, wav = [], ""
        try:
            rows = json.load(open(os.path.join(d, "speakers.json")))
        except Exception:
            pass
    else:
        d, wav, seg = sys.argv[1], sys.argv[2], int(sys.argv[3])
        rows = diarize(wav) if os.path.exists(wav) else []
        if rows:
            json.dump(rows, open(os.path.join(d, "speakers.json"), "w"))
    blocks = parse_blocks(os.path.join(d, "live.txt"))
    out, order = apply_names(d, rows, blocks, seg)
    with open(os.path.join(d, "transcript.txt"), "w") as fh:
        fh.write("# Transcript: %s\n" % os.path.basename(d))
        found = sorted(set(order.values()))
        fh.write("")
    if found:
        try:
            meta = json.load(open(os.path.join(d, "meeting.json")))
        except Exception:
            meta = {}
        meta.setdefault("speakers", {})
        for n in found:
            meta["speakers"].setdefault(str(n), "")
        json.dump(meta, open(os.path.join(d, "meeting.json"), "w"), indent=2)
    with open(os.path.join(d, "transcript.txt"), "a") as fh:
        for who, start, text in out:
            fh.write("\n## [%02d:%02d] %s\n%s\n" % (start // 60, start % 60, who, text))
    print("relabelled %d blocks, %d remote speakers" % (len(out), len(order)))


if __name__ == "__main__":
    main()
