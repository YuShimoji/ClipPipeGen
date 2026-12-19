"""trace-clip-source: from a clip (kirinuki) to the original stream and a section to fetch.

Clips usually link the original stream in their description, often with a
timestamp (``youtu.be/ID?t=5541``, ``watch?v=ID&t=1h32m21s``). This reads the
clip's public metadata with yt-dlp (no media download), lists those links,
and proposes a ``--section`` around the linked moment, padded before and after
so the cause (発端) and the aftermath (余韻) are inside.

With ``--make`` (or ``--decide`` to stop before fetching the section) it never
stops to ask: the section is chosen by the first rule that works and the rule
is logged --
  1. a timestamp in the description,
  1b. the clip's captions found inside the stream's captions (``locate_clip_text``;
     no media download, so it works where media formats answer 403),
  2. the clip's audio found inside the linked stream (``locate_clip``),
  3. the stream's most-replayed peak (YouTube heatmap),
  4. the clip itself as the source,
then ``make-episode`` runs, so one command goes from a clip URL to a
reviewable render. The person judges the render, not the section.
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
from typing import Any, Callable

from src.integrations.asset_fetch import locate_clip, locate_clip_text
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


def parse_hms(value: str) -> float:
    parts = [int(x) for x in value.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    return float(parts[0] * 3600 + parts[1] * 60 + parts[2])


def _hms(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def _cluster(found: list[dict[str, Any]], gap: float) -> list[dict[str, Any]]:
    """Windows of a stitched clip can come from far-apart places; keep the largest group."""
    groups: list[list[dict[str, Any]]] = []
    for w in sorted(found, key=lambda w: w["stream_start"]):
        if groups and w["stream_start"] - groups[-1][-1]["stream_start"] <= gap:
            groups[-1].append(w)
        else:
            groups.append([w])
    return max(groups, key=len) if groups else []


def section_from_match(match: dict[str, Any], *, before: float, after: float, cap: float) -> str | None:
    group = _cluster([w for w in match.get("windows", []) if w["found"]], cap)
    if not group:
        return None
    start = max(0.0, min(w["stream_start"] for w in group) - before)
    end = max(w["stream_start"] + w["length"] for w in group) + after
    return f"{_hms(start)}-{_hms(min(end, start + cap))}"


def heatmap_peak(info: dict[str, Any]) -> float | None:
    marks = [m for m in info.get("heatmap") or [] if isinstance(m, dict) and "value" in m]
    if not marks:
        return None
    return float(max(marks, key=lambda m: m["value"]).get("start_time") or 0.0)


def decide(info: dict[str, Any], found: list[dict[str, Any]], *, prefer: str | None, before: float, after: float, cap: float,
           clip_audio: Callable[[], Path], source_audio: Callable[[str], Path], source_info: Callable[[str], dict[str, Any]],
           locate: Callable[[Path, Path], dict[str, Any]],
           clip_captions: Callable[[], Path] | None = None, source_captions: Callable[[str], Path] | None = None,
           locate_text: Callable[[Path, Path], dict[str, Any]] | None = None) -> dict[str, Any]:
    """Pick source and section without asking. Each rule tried is recorded in ``tried``."""
    tried: list[dict[str, Any]] = []
    pool = list(found)
    if prefer:
        vid = _video_id(prefer) or prefer
        pool = [c for c in pool if c["video_id"] == vid] or [{"video_id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "times": [], "order": -1}]
    clip_url = info.get("webpage_url") or f"https://www.youtube.com/watch?v={info.get('id')}"
    dur = info.get("duration")
    for c in pool:
        if c["times"]:
            return {"source_url": c["url"], "section": propose_section(c["times"][0], dur, before=before, after=after, cap=cap),
                    "method": "description_time", "evidence": {"time": c["times"][0]}, "tried": tried}
    if clip_captions and source_captions and locate_text:
        best: tuple[float, dict[str, Any], dict[str, Any], str] | None = None
        for c in pool[:3]:
            try:
                match = locate_text(clip_captions(), source_captions(c["video_id"]))
            except Exception as exc:  # noqa: BLE001 - recorded, next rule
                tried.append({"rule": "caption_match", "video_id": c["video_id"], "error": str(exc)[:300]})
                continue
            sec = section_from_match(match, before=before, after=after, cap=cap)
            score = sum(w["score"] for w in match.get("windows", []) if w["found"])
            tried.append({"rule": "caption_match", "video_id": c["video_id"], "found": bool(sec), "found_share": match.get("found_share"),
                          "score": round(score, 1), "windows": match.get("windows", [])})
            if sec and (best is None or score > best[0]):
                best = (score, c, match, sec)
        if best:
            _, c, match, sec = best
            return {"source_url": c["url"], "section": sec, "method": "caption_match",
                    "evidence": {"video_id": c["video_id"], "found_share": match.get("found_share"), "score": round(best[0], 1)},
                    "scenes": locate_clip_text.scenes(match), "tried": tried}
    for c in pool[:3]:
        try:
            match = locate(clip_audio(), source_audio(c["video_id"]))
        except Exception as exc:  # noqa: BLE001 - recorded, next rule
            tried.append({"rule": "audio_match", "video_id": c["video_id"], "error": str(exc)[:300]})
            continue
        sec = section_from_match(match, before=before, after=after, cap=cap)
        tried.append({"rule": "audio_match", "video_id": c["video_id"], "found": bool(sec),
                      "windows": [{k: w[k] for k in ("clip_start", "stream_start", "z", "margin", "found")} for w in match.get("windows", [])]})
        if sec:
            return {"source_url": c["url"], "section": sec, "method": "audio_match", "evidence": tried[-1], "tried": tried}
    for c in pool[:3]:
        try:
            peak = heatmap_peak(source_info(c["video_id"]))
        except Exception as exc:  # noqa: BLE001
            tried.append({"rule": "most_replayed", "video_id": c["video_id"], "error": str(exc)[:300]})
            continue
        tried.append({"rule": "most_replayed", "video_id": c["video_id"], "peak": peak})
        if peak is not None:
            return {"source_url": c["url"], "section": propose_section(peak, dur, before=before, after=after, cap=cap),
                    "method": "most_replayed", "evidence": {"peak": peak}, "tried": tried}
    section = None if (dur or 0) <= cap else f"0:00:00-{_hms(cap)}"
    return {"source_url": clip_url, "section": section, "method": "clip_itself", "evidence": {"clip_duration": dur}, "tried": tried}


def _video_id(url: str) -> str | None:
    m = _LINK.search(url)
    return m["id"] if m else None


def _ytdlp_json(ytdlp: str, url: str) -> dict[str, Any]:
    proc = subprocess.run([ytdlp, "-J", "--skip-download", "--no-playlist", url], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"yt-dlp could not read {url}: {proc.stderr[-400:]}")
    return json.loads(proc.stdout)


def _ytdlp_audio(ytdlp: str, url: str, cache: Path, name: str) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    have = sorted(cache.glob(f"{name}.*"))
    if have and not have[0].name.endswith(".part"):
        return have[0]
    proc = subprocess.run([ytdlp, "-f", "worstaudio/bestaudio/worst", "--no-playlist", "-o", str(cache / f"{name}.%(ext)s"), url],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    have = [p for p in sorted(cache.glob(f"{name}.*")) if not p.name.endswith(".part")]
    if proc.returncode != 0 or not have:
        raise RuntimeError(f"yt-dlp could not fetch audio of {url}: {proc.stderr[-400:]}")
    return have[0]


def _ytdlp_captions(ytdlp: str, url: str, cache: Path, name: str, lang: str = "ja") -> Path:
    """Auto (or uploaded) captions as JSON3, no media: served even where media formats answer 403."""
    cache.mkdir(parents=True, exist_ok=True)
    have = sorted(cache.glob(f"{name}.{lang}*.json3"))
    if have:
        return have[0]
    proc = subprocess.run([ytdlp, "--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", f"{lang},{lang}-orig",
                           "--sub-format", "json3", "--no-playlist", "-o", str(cache / f"{name}.%(ext)s"), url],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    have = sorted(cache.glob(f"{name}.{lang}*.json3"))
    if not have:
        raise RuntimeError(f"no {lang} captions for {url}: {proc.stderr[-300:]}")
    return have[0]


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="trace-clip-source", description=__doc__.split("\n\n")[0])
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--clip-url")
    src.add_argument("--info-json", help="saved yt-dlp -J output of the clip")
    parser.add_argument("--yt-dlp-path")
    parser.add_argument("--before", type=float, default=60.0, help="seconds to fetch before the found moment (cause)")
    parser.add_argument("--after", type=float, default=60.0, help="seconds after it to keep (aftermath)")
    parser.add_argument("--cap", type=float, default=600.0, help="longest section to fetch, seconds")
    parser.add_argument("--source-url", help="use this original stream (e.g. one the person already picked) instead of trying each linked one")
    parser.add_argument("--decide", action="store_true", help="choose source and section (may download audio) but do not run make-episode")
    parser.add_argument("--make", action="store_true", help="choose, then run make-episode")
    parser.add_argument("--cache-dir", default="episodes/_trace", help="where clip and stream audio for matching are kept")
    parser.add_argument("--clip-audio", help="local audio of the clip (skips its download)")
    parser.add_argument("--source-audio", help="local audio of the original stream (skips its download)")
    parser.add_argument("--source-info-json", help="saved yt-dlp -J of the original stream (heatmap)")
    parser.add_argument("--no-captions", action="store_true", help="skip matching the clip's captions against the stream's")
    parser.add_argument("--episode-id", help="with --make (default: clip_<clip id>)")
    parser.add_argument("--registered-by", help="with --make")
    args, rest = parser.parse_known_args(argv)
    if args.make and not args.registered_by:
        parser.error("--make needs --registered-by")

    ytdlp = None
    if not (args.info_json and (args.clip_audio or not (args.make or args.decide))):
        ytdlp, _ = discover_yt_dlp(yt_dlp_path=args.yt_dlp_path)
    if args.info_json:
        info = json.loads(Path(args.info_json).read_text(encoding="utf-8"))
    else:
        if not ytdlp:
            print(json.dumps({"ok": False, "error": "yt-dlp not found (install it or pass --yt-dlp-path)"}, ensure_ascii=False))
            return 2
        try:
            info = _ytdlp_json(ytdlp, args.clip_url)
        except RuntimeError as exc:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
            return 2
    found = candidates(info)
    for c in found:
        c["sections"] = [propose_section(t, info.get("duration"), before=args.before, after=args.after, cap=args.cap) for t in c["times"]]
    result: dict[str, Any] = {
        "ok": True,
        "clip": {"id": info.get("id"), "title": info.get("title"), "duration": info.get("duration"), "channel": info.get("channel")},
        "candidates": found,
    }
    if not found:
        result["note"] = "the description links no other video; --decide / --make fall back to the stream you pass with --source-url, else the clip itself"
    if not (args.make or args.decide):
        result["ok"] = bool(found)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if found else 1

    cache = Path(args.cache_dir) / str(info.get("id"))

    def need_ytdlp() -> str:
        if not ytdlp:
            raise RuntimeError("yt-dlp not found")
        return ytdlp

    clip_url = info.get("webpage_url") or f"https://www.youtube.com/watch?v={info.get('id')}"
    decision = decide(
        info, found, prefer=args.source_url, before=args.before, after=args.after, cap=args.cap,
        clip_audio=lambda: Path(args.clip_audio) if args.clip_audio else _ytdlp_audio(need_ytdlp(), clip_url, cache, "clip"),
        source_audio=lambda vid: Path(args.source_audio) if args.source_audio else _ytdlp_audio(need_ytdlp(), f"https://www.youtube.com/watch?v={vid}", cache, f"source_{vid}"),
        source_info=lambda vid: json.loads(Path(args.source_info_json).read_text(encoding="utf-8")) if args.source_info_json else _ytdlp_json(need_ytdlp(), f"https://www.youtube.com/watch?v={vid}"),
        locate=locate_clip.locate_files,
        clip_captions=None if args.no_captions else (lambda: _ytdlp_captions(need_ytdlp(), clip_url, cache, "clip")),
        source_captions=None if args.no_captions else (lambda vid: _ytdlp_captions(need_ytdlp(), f"https://www.youtube.com/watch?v={vid}", cache, f"source_{vid}")),
        locate_text=locate_clip_text.locate_files,
    )
    result["decision"] = decision
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "decision.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stderr if args.make else sys.stdout)
    if not args.make:
        return 0
    from src.cli import make_episode

    episode_id = args.episode_id or f"clip_{info.get('id')}".lower().replace("-", "_")
    section = ["--section", decision["section"]] if decision["section"] else []
    return make_episode.run(["--episode-id", episode_id, "--source-url", decision["source_url"], *section, "--registered-by", args.registered_by,
                             "--reference-decision", (cache / "decision.json").as_posix(), *rest])
