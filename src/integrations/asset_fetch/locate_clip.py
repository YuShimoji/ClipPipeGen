"""Find where a clip's audio sits inside the original stream (no timestamp needed).

Both files are decoded with FFmpeg to mono 8 kHz PCM and reduced to an onset
envelope (rise of log energy per frame). Windows of the clip's envelope are
slid along the stream's envelope; the best normalized correlation, and how far
it stands above the next-best distinct position, say where each window came
from and how sure that is. Clips usually add music and captions but keep the
voices, which carry the onsets, so this works where the description has no
time. FFmpeg measures the levels; NumPy speeds up the sliding correlation
when present, and a pure-Python path does the same without it (slower: a few
minutes for a few-hour stream, since at most six windows are placed).
"""

from __future__ import annotations

import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

RATE = 8000
FRAME_SEC = 0.1
WINDOW_SEC = 30.0
# A window counts as found when its peak is this many standard deviations
# above the mean correlation and clearly above the next distinct peak.
MIN_Z = 6.0
MIN_MARGIN = 1.25
MAX_WINDOWS = 6


def envelope(path: Path, *, frame_sec: float = FRAME_SEC, ffmpeg: str | None = None) -> list[float]:
    """Onset envelope: rise of the RMS level (dB) per frame, measured by FFmpeg itself (fast on hours of audio)."""
    exe = ffmpeg or shutil.which("ffmpeg") or "ffmpeg"
    n = int(RATE * frame_sec)
    af = (f"aresample={RATE},aformat=channel_layouts=mono,asetnsamples=n={n}:p=0,astats=metadata=1:reset=1,"
          "ametadata=mode=print:key=lavfi.astats.Overall.RMS_level:file=-")
    proc = subprocess.run([exe, "-v", "error", "-i", str(path), "-vn", "-af", af, "-f", "null", "-"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg could not read {path.name}: {proc.stderr[-300:]}")
    levels = []
    for line in proc.stdout.splitlines():
        if line.startswith("lavfi.astats.Overall.RMS_level="):
            value = line.split("=", 1)[1].strip()
            try:
                levels.append(max(-100.0, float(value)))
            except ValueError:  # -inf on digital silence
                levels.append(-100.0)
    return [max(0.0, b - a) for a, b in zip(levels, levels[1:])]


def _norm(xs: list[float]) -> list[float]:
    m = sum(xs) / len(xs)
    sd = math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs)) or 1.0
    return [(x - m) / sd for x in xs]


def _correlate(window: list[float], stream: list[float]) -> list[float]:
    w = _norm(window)
    n = len(w)
    try:
        import numpy as np  # optional fast path

        s = np.asarray(stream, dtype=np.float64)
        csum = np.concatenate([[0.0], np.cumsum(s)])
        csq = np.concatenate([[0.0], np.cumsum(s * s)])
        dots = np.correlate(s, np.asarray(w), mode="valid")
        mean = (csum[n:] - csum[:-n]) / n
        var = np.maximum((csq[n:] - csq[:-n]) / n - mean * mean, 1e-12)
        return [float(x) for x in dots / (n * np.sqrt(var))]
    except ImportError:
        pass
    out = []
    total = sum(stream[:n])
    total_sq = sum(x * x for x in stream[:n])
    for k in range(len(stream) - n + 1):
        if k:
            a, b = stream[k - 1], stream[k + n - 1]
            total += b - a
            total_sq += b * b - a * a
        mean = total / n
        sd = math.sqrt(max(total_sq / n - mean * mean, 1e-12))
        seg = stream[k:k + n]
        out.append(sum(p * q for p, q in zip(w, seg)) / (n * sd))
    return out


def locate(clip_env: list[float], stream_env: list[float], *, frame_sec: float = FRAME_SEC, window_sec: float = WINDOW_SEC) -> dict[str, Any]:
    """Place each window of the clip in the stream; return the found windows and the span they cover."""
    n = int(window_sec / frame_sec)
    if len(clip_env) < n or len(stream_env) < n:
        n = min(len(clip_env), len(stream_env))
    starts = list(range(0, max(1, len(clip_env) - n + 1), n))
    if len(starts) > MAX_WINDOWS:  # spread a fixed number of windows over a long clip
        step = (len(starts) - 1) / (MAX_WINDOWS - 1)
        starts = [starts[round(i * step)] for i in range(MAX_WINDOWS)]
    windows = []
    for start in starts:
        win = clip_env[start:start + n]
        if len(win) < n // 2 or max(win) == 0:
            continue
        corr = _correlate(win, stream_env)
        if not corr:
            continue
        best = max(range(len(corr)), key=corr.__getitem__)
        m = sum(corr) / len(corr)
        sd = math.sqrt(sum((c - m) ** 2 for c in corr) / len(corr)) or 1.0
        guard = int(2 * window_sec / frame_sec)
        rest = [c for i, c in enumerate(corr) if abs(i - best) > guard]
        second = max(rest) if rest else m
        z = (corr[best] - m) / sd
        margin = (corr[best] - m) / max(second - m, 1e-9)
        windows.append({
            "clip_start": round(start * frame_sec, 2),
            "stream_start": round(float(best) * frame_sec, 2),
            "length": round(len(win) * frame_sec, 2),
            "z": round(float(z), 2),
            "margin": round(float(margin), 2),
            "found": bool(z >= MIN_Z and margin >= MIN_MARGIN),
        })
    found = [w for w in windows if w["found"]]
    result: dict[str, Any] = {"windows": windows, "found": bool(found)}
    if found:
        result["stream_start"] = min(w["stream_start"] for w in found)
        result["stream_end"] = max(w["stream_start"] + w["length"] for w in found)
    return result


def locate_files(clip: Path, stream: Path, **kw: Any) -> dict[str, Any]:
    return locate(envelope(clip), envelope(stream), **kw)
