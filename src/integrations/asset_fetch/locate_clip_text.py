"""Find where a clip sits inside the original stream from their YouTube captions (no media download).

Both videos' auto captions (JSON3, fetched with yt-dlp ``--skip-download``)
are reduced to character 3-grams with times. For each window of the clip,
3-grams that are rare in the stream vote for the 10-second bins where they
occur there; the bin with the most votes (summed over 40 seconds) is where the
window came from, and how far it stands above the next distinct bin says how
sure that is. The same voices are recognized in the clip and in the stream,
so the words match even where the clip adds music, captions or cuts.

Added 2026-12-20: on U9 every YouTube media format answered HTTP 403 while
captions were still served, so the clip's audio could not be matched; the
captions placed all 47 windows of SNv1zRChA4o inside Kfu13pGNAms 2:01-3:10.
"""

from __future__ import annotations

import collections
import json
from pathlib import Path
from typing import Any

WINDOW_SEC = 20.0
BIN_SEC = 10.0
SPAN_BINS = 4  # votes are summed over this many neighbouring bins (40 s)
MAX_OCCURRENCES = 30  # a 3-gram seen more often than this in the stream does not vote
MIN_SCORE = 10.0
MIN_RATIO = 2.0  # best must be this many times the next distinct position


def chars(doc: dict[str, Any]) -> list[tuple[float, str]]:
    """(seconds, character) for every non-space character of a JSON3 caption document."""
    out: list[tuple[float, str]] = []
    for ev in doc.get("events") or []:
        t0 = ev.get("tStartMs", 0)
        for seg in ev.get("segs") or []:
            t = (t0 + seg.get("tOffsetMs", 0)) / 1000.0
            out.extend((t, c) for c in seg.get("utf8", "") if not c.isspace())
    return out


def _grams(cs: list[tuple[float, str]], n: int = 3) -> list[tuple[str, float]]:
    return [("".join(c for _, c in cs[i:i + n]), cs[i][0]) for i in range(len(cs) - n + 1)]


def locate(clip: list[tuple[float, str]], stream: list[tuple[float, str]], *, window_sec: float = WINDOW_SEC) -> dict[str, Any]:
    """Place each window of the clip in the stream (same window shape as ``locate_clip.locate``)."""
    index: dict[str, list[float]] = collections.defaultdict(list)
    for g, t in _grams(stream):
        index[g].append(t)
    windows: list[dict[str, Any]] = []
    if not clip:
        return {"windows": windows, "found": False}
    t = 0.0
    end = clip[-1][0]
    while t <= end:
        grams = {g for g, _ in _grams([c for c in clip if t <= c[0] < t + window_sec])}
        votes: collections.Counter[int] = collections.Counter()
        for g in grams:
            ts = index.get(g, [])
            if 0 < len(ts) <= MAX_OCCURRENCES:
                for x in ts:
                    votes[int(x // BIN_SEC)] += 1.0 / len(ts)
        if votes:
            agg = {b: sum(votes.get(b + k, 0.0) for k in range(-1, SPAN_BINS - 1)) for b in votes}
            best = max(agg, key=agg.__getitem__)
            second = max((s for b, s in agg.items() if abs(b - best) > SPAN_BINS + 2), default=0.0)
            score = agg[best]
            windows.append({
                "clip_start": round(t, 2),
                "stream_start": round(best * BIN_SEC, 2),
                "length": window_sec,
                "score": round(score, 1),
                "second": round(second, 1),
                "found": bool(score >= MIN_SCORE and score >= MIN_RATIO * max(second, 1e-9)),
            })
        t += window_sec
    found = [w for w in windows if w["found"]]
    result: dict[str, Any] = {"windows": windows, "found": bool(found), "found_share": round(len(found) / max(len(windows), 1), 3)}
    if found:
        result["stream_start"] = min(w["stream_start"] for w in found)
        result["stream_end"] = max(w["stream_start"] + w["length"] for w in found)
    return result


def scenes(match: dict[str, Any], *, gap: float = 60.0) -> list[dict[str, Any]]:
    """Merge found windows that follow each other in the stream into the clip's scenes, in clip order."""
    out: list[dict[str, Any]] = []
    for w in sorted((w for w in match.get("windows", []) if w["found"]), key=lambda w: w["clip_start"]):
        s0, s1 = w["stream_start"], w["stream_start"] + w["length"]
        if out and 0 <= s0 - out[-1]["stream_end"] + w["length"] <= gap + w["length"] and s0 >= out[-1]["stream_start"]:
            out[-1]["stream_end"] = max(out[-1]["stream_end"], s1)
            out[-1]["clip_end"] = w["clip_start"] + w["length"]
        else:
            out.append({"clip_start": w["clip_start"], "clip_end": w["clip_start"] + w["length"], "stream_start": s0, "stream_end": s1})
    return out


def locate_files(clip: Path, stream: Path, **kw: Any) -> dict[str, Any]:
    load = lambda p: chars(json.loads(Path(p).read_text(encoding="utf-8")))  # noqa: E731
    return locate(load(clip), load(stream), **kw)
