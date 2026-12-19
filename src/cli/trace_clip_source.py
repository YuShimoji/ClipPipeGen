"""trace-clip-source: from a clip (kirinuki) to the original stream and a section to fetch.

Clips usually link the original stream in their description, often with a
timestamp (``youtu.be/ID?t=5541``, ``watch?v=ID&t=1h32m21s``). This reads the
clip's public metadata with yt-dlp (no media download), lists those links,
and proposes a ``--section`` around the linked moment, padded before and after
so the cause (発端) and the aftermath (余韻) are inside.

With ``--make`` it goes straight on to ``make-episode`` with the best
candidate, so one command runs from a clip URL to a reviewable render.
``--info-json`` reads saved metadata instead of calling yt-dlp (tests,
offline work). Nothing here decides which moment is right: the candidates and
how they were found are printed and logged; the editor can rerun with another.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from src.integrations.asset_fetch.yt_dlp_video import discover_yt_dlp

_LINK = re.compile(
    r"https?://(?:www\.|m\.)?(?:youtube\.com/(?:watch\?[^\s]*?v=|live/|shorts/)|youtu\.be/)"
    r"(?P<id>[A-Za-z0-9_-]{11})(?P<rest>[^\s)」』]*)"
)
_T = re.compile(r"[?&#]t=(?P<t>[0-9hms]+)")
_HMS = re.compile(r"^(?:(?P<h>\d+)h)?(?:(?P<m>\d+)m)?(?:(?P<s>\d+)s?)?$")


def parse_t(value: str) -> float | None:
    if value.isdigit():
        return float(value)
    m = _HMS.match(value)
    if not m or not any(m.groupdict().values()):
        return None
    return float(int(m["h"] or 0) * 3600 + int(m["m"] or 0) * 60 + int(m["s"] or 0))


def candidates(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Linked videos other than the clip itself, timestamped ones first, in description order."""
    own = info.get("id")
    seen: dict[str, dict[str, Any]] = {}
    for order, m in enumerate(_LINK.finditer(info.get("description") or "")):
        vid = m["id"]
        if vid == own:
            continue
        tm = _T.search(m["rest"] or "")
        t = parse_t(tm["t"]) if tm else None
        line = next((ln.strip() for ln in (info.get("description") or "").splitlines() if m.group(0) in ln), "")
        entry = seen.setdefault(vid, {"video_id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "times": [], "order": order, "context": line[:120]})
        if t is not None and t not in entry["times"]:
            entry["times"].append(t)
    return sorted(seen.values(), key=lambda e: (not e["times"], e["order"]))


def propose_section(t: float, clip_duration: float | None, *, before: float = 60.0, after: float = 60.0, cap: float = 600.0) -> str:
    length = min(cap, max(120.0, (clip_duration or 120.0) + after))
    start = max(0.0, t - before)
    return f"{_hms(start)}-{_hms(t + length)}"


def _hms(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="trace-clip-source", description=__doc__.split("\n\n")[0])
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--clip-url")
    src.add_argument("--info-json", help="saved yt-dlp -J output of the clip")
    parser.add_argument("--yt-dlp-path")
    parser.add_argument("--before", type=float, default=60.0, help="seconds to fetch before the linked moment (cause)")
    parser.add_argument("--after", type=float, default=60.0, help="seconds beyond the clip's length to keep (aftermath)")
    parser.add_argument("--make", action="store_true", help="run make-episode with the first timestamped candidate")
    parser.add_argument("--episode-id", help="with --make (default: clip_<clip id>)")
    parser.add_argument("--registered-by", help="with --make")
    args, rest = parser.parse_known_args(argv)

    if args.info_json:
        info = json.loads(Path(args.info_json).read_text(encoding="utf-8"))
    else:
        ytdlp, _ = discover_yt_dlp(yt_dlp_path=args.yt_dlp_path)
        if not ytdlp:
            print(json.dumps({"ok": False, "error": "yt-dlp not found (install it or pass --yt-dlp-path)"}, ensure_ascii=False))
            return 2
        proc = subprocess.run([ytdlp, "-J", "--skip-download", "--no-playlist", args.clip_url], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            print(json.dumps({"ok": False, "error": "yt-dlp could not read the clip", "stderr": proc.stderr[-800:]}, ensure_ascii=False))
            return 2
        info = json.loads(proc.stdout)
    found = candidates(info)
    for c in found:
        c["sections"] = [propose_section(t, info.get("duration"), before=args.before, after=args.after) for t in c["times"]]
    result = {
        "ok": bool(found),
        "clip": {"id": info.get("id"), "title": info.get("title"), "duration": info.get("duration"), "channel": info.get("channel")},
        "candidates": found,
    }
    if not found:
        result["note"] = "the clip's description links no other video; pass the original URL to make-episode yourself"
    print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stderr if args.make else sys.stdout)
    if not args.make:
        return 0 if found else 1
    best = next((c for c in found if c["times"]), None)
    if best is None:
        print(json.dumps({"ok": False, "state": "stopped", "reason": "no timestamped link to the original stream in the clip's description"}, ensure_ascii=False))
        return 1
    if not args.registered_by:
        parser.error("--make needs --registered-by")
    from src.cli import make_episode

    episode_id = args.episode_id or f"clip_{info.get('id')}".lower().replace("-", "_")
    return make_episode.run(
        ["--episode-id", episode_id, "--source-url", best["url"], "--section", best["sections"][0], "--registered-by", args.registered_by, *rest]
    )
