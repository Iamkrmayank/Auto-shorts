# render_shorts.py
# Usage: python render_shorts.py <VIDEO_PATH> <TRANSCRIPT_JSON> <HIGHLIGHTS_JSON>
import json, sys, subprocess, os
from pathlib import Path

def run(cmd):
    p = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if p.returncode != 0:
        raise RuntimeError(p.stdout)
    return p.stdout

def ts(s):
    h=int(s//3600); m=int((s%3600)//60); sec=int(s%60); ms=int(round((s-int(s))*1000))
    return f"{h:02}:{m:02}:{sec:02},{ms:03}"

def write_srt(lines, path:Path):
    with path.open("w", encoding="utf-8") as f:
        for i,(s,e,t) in enumerate(lines,1):
            f.write(f"{i}\n{ts(s)} --> {ts(e)}\n{t.strip()}\n\n")

def slice_transcript(tr, t0, t1):
    out=[]
    for seg in tr:
        s,e = float(seg["start"]), float(seg["end"])
        if e < t0 or s > t1: 
            continue
        out.append((max(s,t0)-t0, min(e,t1)-t0, seg.get("text","")))
    return out

if __name__ == "__main__":
    if len(sys.argv)<4:
        print("Usage: python render_shorts.py <VIDEO_PATH> <TRANSCRIPT_JSON> <HIGHLIGHTS_JSON>")
        sys.exit(1)

    video = sys.argv[1]
    transcript = json.load(open(sys.argv[2], encoding="utf-8"))
    clips = json.load(open(sys.argv[3], encoding="utf-8"))
    outdir = Path(os.getenv("OUTPUT_DIR","./shorts")); outdir.mkdir(exist_ok=True)

    for i,c in enumerate(clips,1):
        t0, t1 = float(c["start"]), float(c["end"])
        srt_lines = slice_transcript(transcript, t0, t1)
        if not srt_lines:
            # fall back to one-line caption from the highlight text
            srt_lines = [(0.0, t1-t0, c.get("text",""))]

        srt = outdir / f"tmp_{i:02}.srt"
        write_srt(srt_lines, srt)
        cut = outdir / f"cut_{i:02}.mp4"
        out = outdir / f"short_{i:02}.mp4"

        # 1) cut fast (copy)
        run([
            "ffmpeg","-hide_banner","-loglevel","error",
            "-ss", str(t0), "-to", str(t1), "-i", video,
            "-c","copy", str(cut)
        ])
        # 2) reframe to 1080x1920 and burn captions
        vf = (
          "scale=1080:1920:force_original_aspect_ratio=decrease,"
          "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,format=yuv420p,"
          f"subtitles='{srt.as_posix()}'"
        )
        run([
            "ffmpeg","-hide_banner","-loglevel","error",
            "-i", str(cut),
            "-vf", vf,
            "-c:v","libx264","-profile:v","high","-pix_fmt","yuv420p",
            "-r","30","-b:v","6000k",
            "-c:a","aac","-b:a","160k",
            str(out)
        ])
        try: cut.unlink(); srt.unlink()
        except: pass

    print(f"Done. See {outdir}")
