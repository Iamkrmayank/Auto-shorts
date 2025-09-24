# score_highlights.py
# Usage:
#   python score_highlights.py <VIDEO_PATH> <TRANSCRIPT_JSON> [OUTPUT_JSON]
# Produces a highlights JSON with top-scoring 20–40s windows.

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import List, Dict

# -------- Settings --------
MIN_LEN = float(os.getenv("HIGHLIGHT_MIN_LEN", 20))
MAX_LEN = float(os.getenv("HIGHLIGHT_MAX_LEN", 40))
STEP    = float(os.getenv("HIGHLIGHT_STEP", 5))
TOP_N   = int(os.getenv("HIGHLIGHT_TOP_N", 4))
SCENE_THRESHOLD = float(os.getenv("SCENE_THRESHOLD", 0.3))  # set <=0 to disable

DEFAULT_KEYWORDS = [
    "secret","tip","mistake","hack","lesson",
    "why","how","roar","wake","help","trick",
    "warning","best","worst","avoid","finally",
]

# Allow overriding keywords via env (comma-separated)
if os.getenv("HIGHLIGHT_KEYWORDS"):
    DEFAULT_KEYWORDS = [k.strip().lower() for k in os.getenv("HIGHLIGHT_KEYWORDS").split(",") if k.strip()]

# --------------------------

def _run(cmd: List[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def mean_loudness_db(video: str, start: float, end: float) -> float:
    """Return mean_volume (dB) for the slice using ffmpeg volumedetect. If ffmpeg fails, return -60 dB."""
    try:
        p = _run([
            "ffmpeg","-hide_banner","-loglevel","error",
            "-ss", str(max(0, start)), "-to", str(end),
            "-i", video, "-vn",
            "-filter:a","volumedetect",
            "-f","null","-"
        ])
        if p.returncode != 0:
            return -60.0
        m = re.search(r"mean_volume:\s*([-\d\.]+) dB", p.stderr)
        return float(m.group(1)) if m else -60.0
    except Exception:
        return -60.0


def scene_change_times(video: str, thr: float) -> List[float]:
    if thr <= 0:
        return []
    p = _run([
        "ffmpeg","-hide_banner","-loglevel","error",
        "-i", video,
        "-vf", f"select='gt(scene,{thr})',showinfo",
        "-an","-f","null","-"
    ])
    times = []
    for line in p.stderr.splitlines():
        if "showinfo" in line and "pts_time:" in line:
            try:
                t = float(line.split("pts_time:")[1].split()[0])
                times.append(t)
            except Exception:
                pass
    return times


def keyword_score(text: str, keywords: List[str]) -> float:
    t = text.lower()
    hits = sum(1 for k in keywords if k in t)
    return min(1.0, hits/3)


def merge_segments(segments: List[Dict], max_gap: float = 1.0) -> List[Dict]:
    merged = []
    cur = None
    for s in segments:
        if not cur:
            cur = {"start": float(s["start"]), "end": float(s["end"]), "text": s.get("text","" )}
        else:
            if float(s["start"]) - cur["end"] <= max_gap:
                cur["end"] = float(s["end"])
                cur["text"] += " " + s.get("text","" )
            else:
                merged.append(cur); cur=None; cur = {"start": float(s["start"]), "end": float(s["end"]), "text": s.get("text","" )}
    if cur: merged.append(cur)
    return merged


def clip_candidates(blocks: List[Dict], min_len=MIN_LEN, max_len=MAX_LEN, step=STEP):
    cands = []
    for b in blocks:
        base_s = max(0.0, float(b["start"]) - 3.0)
        base_e = float(b["end"]) + 3.0
        t = base_s
        while t + min_len <= base_e:
            w_end = min(t + max_len, base_e)
            cands.append((t, w_end, b["text"]))
            t += step
    return cands


def deoverlap_top(scored: List[Dict], top_n: int) -> List[Dict]:
    chosen = []
    def overlaps(a,b):
        return not (a["end"] <= b["start"] or b["end"] <= a["start"]) 
    for c in scored:
        if all(not overlaps(c, x) for x in chosen):
            chosen.append(c)
        if len(chosen) == top_n:
            break
    return chosen


def main():
    if len(sys.argv) < 3:
        print("Usage: python score_highlights.py <VIDEO_PATH> <TRANSCRIPT_JSON> [OUTPUT_JSON]")
        sys.exit(1)

    video = sys.argv[1]
    transcript_path = Path(sys.argv[2])
    out_path = Path(sys.argv[3]) if len(sys.argv) > 3 else Path("highlights.json")

    segments = json.loads(transcript_path.read_text(encoding="utf-8"))
    # If transcript is a dict with "segments", unwrap it
    if isinstance(segments, dict) and "segments" in segments:
        segments = segments["segments"]

    blocks = merge_segments(segments)
    cands = clip_candidates(blocks)

    scenes = scene_change_times(video, SCENE_THRESHOLD)

    def scene_bonus(s, e):
        for t in scenes:
            if abs(t - s) < 1.0 or abs(t - e) < 1.0:
                return 0.15
        return 0.0

    scored = []
    for (s, e, txt) in cands:
        k = keyword_score(txt, DEFAULT_KEYWORDS)
        loud = mean_loudness_db(video, s, e)      # -60 .. 0 dB
        loud_norm = max(0.0, min(1.0, (loud + 60)/60))
        scb = scene_bonus(s, e)
        score = 0.55*k + 0.35*loud_norm + scb
        scored.append({"start": round(s,3), "end": round(e,3), "text": txt.strip(), "score": round(score,4)})

    scored.sort(key=lambda x: x["score"], reverse=True)
    chosen = deoverlap_top(scored, TOP_N)

    out_path.write_text(json.dumps(chosen, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[score_highlights] wrote {out_path} with {len(chosen)} clips")

if __name__ == "__main__":
    main()
