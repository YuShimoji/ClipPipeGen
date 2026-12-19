"""Cut one still from a rendered video and read its length (FFmpeg / FFprobe).

Used by preview entries (unit 4): the pipeline module stays free of FFmpeg and
receives these two functions from the CLI.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

THUMB_FILTER = "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2"


def cut_still(video: Path, t: float, out: Path) -> bool:
    exe = shutil.which("ffmpeg") or "ffmpeg"
    cmd = [exe, "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf", THUMB_FILTER, "-q:v", "3", str(out)]
    return subprocess.run(cmd, capture_output=True).returncode == 0 and out.is_file()


def probe_duration(video: Path) -> float | None:
    exe = shutil.which("ffprobe") or "ffprobe"
    r = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None
