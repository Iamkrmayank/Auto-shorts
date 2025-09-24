# yt_download.py
import sys, os
from pathlib import Path

def die(msg, code=2):
    print(msg, file=sys.stderr); sys.exit(code)

try:
    from yt_dlp import YoutubeDL
except Exception:
    die("yt-dlp not installed. Run: pip install yt-dlp")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        die("Usage: python yt_download.py <YOUTUBE_URL>")
    url = sys.argv[1]

    # Ensure ffmpeg is available for muxing
    # (yt-dlp will try to merge video+audio into mp4)
    ydl_opts = {
        "format": "bv*+ba/best",
        "outtmpl": "%(title)s.%(ext)s",
        "noplaylist": True,
        "merge_output_format": "mp4",
        "quiet": True,
        "nocheckcertificate": True,  # helps on some Windows setups
    }

    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            path = Path(ydl.prepare_filename(info))
            # Ensure .mp4 path when merge_output_format is mp4
            if path.suffix.lower() != ".mp4":
                path = path.with_suffix(".mp4")
            print(str(path.resolve()))  # <— auto_shorts.py reads this
    except Exception as e:
        die(f"[yt_download] Error: {e}")
