# transcribe.py
import os, sys, json, mimetypes, requests, subprocess, shutil
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

AZURE_WHISPER_URL = os.getenv("AZURE_WHISPER_URL")
AZURE_API_KEY     = os.getenv("AZURE_API_KEY")

def _assert_env():
    if not AZURE_WHISPER_URL or not AZURE_API_KEY:
        raise RuntimeError("Missing AZURE_WHISPER_URL or AZURE_API_KEY in .env")

def _guess_mime(p: Path) -> str:
    return mimetypes.guess_type(p.name)[0] or "application/octet-stream"

def _ffprobe_duration(video_path: str) -> float | None:
    if not shutil.which("ffprobe"):
        return None
    try:
        out = subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", video_path
        ], text=True).strip()
        return float(out)
    except Exception:
        return None

def _to_segments_verbose_json(data: dict) -> list[dict]:
    # Azure/OpenAI verbose JSON typically: {"text": "...", "segments":[{"start":0.0,"end":3.0,"text":"..."}]}
    segs = []
    for s in data.get("segments", []):
        # Some responses nest text in "text", others in "tokens"; we only need s["text"]
        if "start" in s and "end" in s and "text" in s:
            segs.append({"start": float(s["start"]), "end": float(s["end"]), "text": s["text"]})
    return segs

def transcribe_audio(src_media: str, out_path: Path) -> list[dict]:
    _assert_env()
    p = Path(src_media)
    if not p.exists():
        raise FileNotFoundError(f"Not found: {p}")

    headers = {"api-key": AZURE_API_KEY}
    files = {
        "file": (p.name, open(p, "rb"), _guess_mime(p)),
        # IMPORTANT: ask for segments
        "response_format": (None, "verbose_json"),
        # Optional hints:
        # "language": (None, "en"),
        # "temperature": (None, "0"),
    }

    print("[transcribe] sending to Azure Whisper (verbose_json)…")
    r = requests.post(AZURE_WHISPER_URL, headers=headers, files=files, timeout=600)
    r.raise_for_status()

    # Persist the raw API response for debugging
    raw = r.json()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)

    segs = _to_segments_verbose_json(raw)
    if not segs:
        # Fallback: if service returned only plain text in "text", create fake segments
        print("[transcribe] No segments in response. Building naive segments from text…")
        text = raw.get("text", "")
        segs = build_naive_segments(text, src_media)

        # overwrite out_path with our normalized schema for downstream
        with out_path.open("w", encoding="utf-8") as f:
            json.dump(segs, f, ensure_ascii=False, indent=2)
    else:
        # overwrite out_path with just the segments (what downstream expects)
        with out_path.open("w", encoding="utf-8") as f:
            json.dump(segs, f, ensure_ascii=False, indent=2)

    print(f"[transcribe] wrote {len(segs)} segments → {out_path}")
    return segs

def build_naive_segments(text: str, media_path: str) -> list[dict]:
    """
    Fallback when we only have a big 'text' and no timestamps:
    - Split into sentences.
    - Distribute evenly across the media duration (if known), else 3s per sentence.
    """
    import re
    sents = [s.strip() for s in re.split(r'(?<=[.!?])\\s+', text) if s.strip()]
    if not sents:
        return []

    dur = _ffprobe_duration(media_path) or (len(sents) * 3.0)
    per = max(2.5, dur / max(1, len(sents)))  # >= 2.5s per sentence
    segs = []
    t = 0.0
    for s in sents:
        start = t
        end = min(dur, t + per)
        segs.append({"start": float(start), "end": float(end), "text": s})
        t = end
        if t >= dur: break
    return segs

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python transcribe.py <AUDIO_OR_VIDEO_FILE> <OUTPUT_JSON>")
        sys.exit(1)
    src, out = sys.argv[1], Path(sys.argv[2])
    transcribe_audio(src, out)
