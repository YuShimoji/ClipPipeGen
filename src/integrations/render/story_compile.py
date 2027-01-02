"""ED-23: weave ranges from several streams into one story video.

A plan (JSON) lists items in output order. An item is either a ``card`` (a
black explanation card that carries the viewer over a jump in time) or a
``clip`` (one source range with its own captions). Everything drawn comes from
the plan: topic tag, source date and title, speaker-coloured captions, one
emphasis style, and punch-in zooms. No generated pictures or voices are used.

Caption and zoom times are written in source-file seconds, so a range can be
trimmed without retiming what is inside it. FFmpeg stays in this module.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Mapping

PLAN_SCHEMA = "clippipegen.story_plan.v1"
RECEIPT_SCHEMA = "clippipegen.story_render.v1"
DURATION_TOLERANCE_SEC = 0.15
MIN_CAPTION_SEC = 0.4
MAX_LINE_CHARS = 22


class StoryPlanError(Exception):
    """The plan cannot be rendered as written."""


def load_plan(path: Path) -> dict[str, Any]:
    try:
        plan = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StoryPlanError(f"plan unreadable: {path}: {exc}") from exc
    validate_plan(plan)
    return plan


def validate_plan(plan: Mapping[str, Any]) -> None:
    if plan.get("schema_version") != PLAN_SCHEMA:
        raise StoryPlanError(f"unsupported plan schema: {plan.get('schema_version')}")
    if not plan.get("items"):
        raise StoryPlanError("plan.items is empty")
    if not isinstance(plan.get("card_sound", False), bool):
        raise StoryPlanError("card_sound must be true or false")
    speakers = plan.get("speakers") or {}
    for name, colour in speakers.items():
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(colour)):
            raise StoryPlanError(f"speakers.{name} must be #RRGGBB")
    for n, item in enumerate(plan["items"]):
        where = f"items[{n}]"
        if item.get("kind") == "card":
            if not item.get("text") or float(item.get("seconds", 0)) <= 0:
                raise StoryPlanError(f"{where}: a card needs text and seconds")
            continue
        if item.get("kind") != "clip":
            raise StoryPlanError(f"{where}: kind must be card or clip")
        if item.get("source") not in (plan.get("sources") or {}):
            raise StoryPlanError(f"{where}: unknown source {item.get('source')}")
        start, end = float(item["start"]), float(item["end"])
        if not 0 <= start < end:
            raise StoryPlanError(f"{where}: start must be before end")
        last = start
        for cue in item.get("captions") or []:
            a, b = float(cue["start"]), float(cue["end"])
            if a < last - 1e-6 or b > end + 1e-6 or b - a < MIN_CAPTION_SEC:
                raise StoryPlanError(f"{where}: caption {cue['text']!r} overlaps, is too short, or leaves the range")
            if cue.get("speaker") not in speakers:
                raise StoryPlanError(f"{where}: unknown speaker {cue.get('speaker')}")
            if any(len(line) > MAX_LINE_CHARS for line in cue["text"].split("\n")) or cue["text"].count("\n") > 1:
                raise StoryPlanError(f"{where}: caption {cue['text']!r} needs at most 2 lines of {MAX_LINE_CHARS}")
            last = b
        for zoom in item.get("zooms") or []:
            if not (start <= zoom["start"] < zoom["end"] <= end and 1 < zoom["scale"] <= 2.5):
                raise StoryPlanError(f"{where}: zoom outside the range or scale not in (1, 2.5]")


def segments(plan: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Cut every clip at its zoom edges; each segment has one constant framing."""
    out: list[dict[str, Any]] = []
    for n, item in enumerate(plan["items"]):
        if item["kind"] == "card":
            out.append({"item": n, "card": True, "length": float(item["seconds"])})
            continue
        edges = {float(item["start"]), float(item["end"])}
        for zoom in item.get("zooms") or []:
            edges |= {float(zoom["start"]), float(zoom["end"])}
        marks = sorted(edges)
        for a, b in zip(marks, marks[1:]):
            zoom = next((z for z in item.get("zooms") or [] if z["start"] <= a and b <= z["end"]), None)
            out.append({"item": n, "card": False, "source": item["source"], "start": a, "end": b, "length": b - a, "zoom": zoom})
    return out


def item_offsets(plan: Mapping[str, Any]) -> tuple[list[float], float]:
    offsets, at = [], 0.0
    for item in plan["items"]:
        offsets.append(at)
        at += float(item["seconds"]) if item["kind"] == "card" else float(item["end"]) - float(item["start"])
    return offsets, at


def _ass_time(value: float) -> str:
    cs = int(round(value * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _ass_colour(rgb: str) -> str:
    return f"&H00{rgb[5:7]}{rgb[3:5]}{rgb[1:3]}".upper()


def _ass_text(text: str) -> str:
    return text.replace("\\", "＼").replace("{", "（").replace("}", "）").replace("\n", "\\N")


def emphasis_scale(text: str) -> int:
    """Percent that keeps the longest emphasised line inside the frame (about 148 px per full-width glyph at 100%)."""
    longest = max(len(line) for line in text.split("\n"))
    return min(100, int(100 * 1760 / (148 * longest)))


def build_ass(plan: Mapping[str, Any]) -> str:
    """Coordinates are for a 1920x1080 canvas; libass scales them."""
    fonts = plan.get("fonts") or {}
    pop, serif = fonts.get("caption", "Keifont"), fonts.get("card", "Yu Mincho Demibold")
    white, black = "&H00FFFFFF", "&H00000000"

    def style(name: str, font: str, size: int, fill: str, edge: str, width: float, align: int, margin: int, box: int = 1, bold: int = 0) -> str:
        return f"Style: {name},{font},{size},{fill},{fill},{edge},{edge},{bold},0,0,0,100,100,0,0,{box},{width},0,{align},40,40,{margin},1"

    styles = [
        style("Card", serif, 132, white, black, 0, 5, 0, bold=1),
        style("Emph", serif, 190, white, black, 15, 2, 44, bold=1),
        style("Topic", pop, 44, white, "&H00A0307A", 12, 9, 26, box=3),
        style("Credit", pop, 32, white, black, 6, 9, 96),
    ]
    # White glyphs with a speaker-coloured edge, plus a wider white edge drawn below it.
    for name, colour in (plan.get("speakers") or {}).items():
        styles.append(style(f"S_{name}", pop, 96, white, _ass_colour(colour), 8, 2, 58))
        styles.append(style(f"B_{name}", pop, 96, black, black, 14, 2, 58))
    events = []

    def event(layer: int, a: float, b: float, name: str, text: str, tags: str = "") -> None:
        events.append(f"Dialogue: {layer},{_ass_time(a)},{_ass_time(b)},{name},,0,0,0,,{tags}{_ass_text(text)}")

    offsets, _ = item_offsets(plan)
    for item, at in zip(plan["items"], offsets):
        if item["kind"] == "card":
            event(2, at, at + float(item["seconds"]), "Card", item["text"], "{\\fad(180,180)}")
            continue
        shift, end = at - float(item["start"]), at + float(item["end"]) - float(item["start"])
        if plan.get("topic"):
            event(3, at, end, "Topic", f" {plan['topic']} ")
        event(3, at, end, "Credit", plan["sources"][item["source"]]["credit"])
        for cue in item.get("captions") or []:
            a, b = float(cue["start"]) + shift, float(cue["end"]) + shift
            if cue.get("emphasis"):
                full = emphasis_scale(cue["text"])
                small = round(full * 0.88)
                event(2, a, b, "Emph", cue["text"], f"{{\\fscx{small}\\fscy{small}\\t(0,110,\\fscx{full}\\fscy{full})}}")
            else:
                event(1, a, b, f"B_{cue['speaker']}", cue["text"])
                event(2, a, b, f"S_{cue['speaker']}", cue["text"])
    return "\n".join([
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1920", "PlayResY: 1080", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,"
        "ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        *styles, "", "[Events]",
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text", *events, "",
    ])


def build_filter(plan: Mapping[str, Any], segs: list[dict[str, Any]], ass_name: str) -> str:
    fps, parts = int(plan.get("fps", 60)), []
    for k, seg in enumerate(segs):
        video = f"[{k}:v:0]setpts=PTS-STARTPTS"
        if seg.get("zoom"):
            z = seg["zoom"]
            # x/y name the face centre as a share of the frame; the crop never leaves it.
            video += (f",crop=w=iw/{z['scale']}:h=ih/{z['scale']}:x='max(0,min(iw-ow,iw*{z['x']}-ow/2))'"
                      f":y='max(0,min(ih-oh,ih*{z['y']}-oh/2))'")
        parts.append(f"{video},scale=1920:1080:flags=lanczos,fps={fps},setsar=1,format=yuv420p,trim=duration={seg['length']:.3f}[v{k}]")
        audio = f"[{k}:a:0]" if not seg["card"] else f"[{k}:a]"
        fade = f",afade=t=in:d=0.03,afade=t=out:st={max(0.0, seg['length'] - 0.03):.3f}:d=0.03" if not seg["card"] else ""
        parts.append(f"{audio}asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={seg['length']:.3f}{fade}[a{k}]")
    parts.append("".join(f"[v{k}][a{k}]" for k in range(len(segs))) + f"concat=n={len(segs)}:v=1:a=1[vc][ac]")
    parts.append(f"[vc]ass={ass_name}[vout]")
    parts.append("[ac]loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    return ";\n".join(parts)


CHIME = "0.16*sin(2*PI*659*t)*exp(-5*t)+0.11*sin(2*PI*988*max(0,t-0.14))*exp(-5*max(0,t-0.14))*gt(t,0.14)"


def card_audio(plan: Mapping[str, Any], length: float) -> str:
    """Silence, or with ``card_sound`` a soft two-note chime generated here (no sound files are used)."""
    if not plan.get("card_sound"):
        return "anullsrc=r=48000:cl=stereo"
    return f"aevalsrc=exprs='{CHIME}|{CHIME}':s=48000"  # endless like anullsrc; the input -t cuts it


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def render(plan_path: Path, output_dir: Path, *, encoder: str = "libx264", ffmpeg: str | None = None, ffprobe: str | None = None,
           run: Callable[..., Any] = subprocess.run) -> dict[str, Any]:
    plan = load_plan(plan_path)
    ffmpeg, ffprobe = ffmpeg or shutil.which("ffmpeg") or "ffmpeg", ffprobe or shutil.which("ffprobe") or "ffprobe"
    sources = {k: (plan_path.parent / v["path"]).resolve() for k, v in (plan.get("sources") or {}).items()}
    missing = [str(p) for p in sources.values() if not p.is_file()]
    if missing:
        raise StoryPlanError("source missing: " + ", ".join(missing))
    output_dir.mkdir(parents=True, exist_ok=False)
    segs = segments(plan)
    (output_dir / "story.ass").write_text(build_ass(plan), encoding="utf-8")
    (output_dir / "filter.txt").write_text(build_filter(plan, segs, "story.ass"), encoding="utf-8")
    command = [ffmpeg, "-hide_banner", "-loglevel", "verbose", "-nostats", "-y"]
    for seg in segs:
        if seg["card"]:
            command += ["-f", "lavfi", "-t", f"{seg['length']:.3f}", "-i",
                        f"color=c=black:s=1920x1080:r=60[out0];{card_audio(plan, seg['length'])}[out1]"]
        else:
            command += ["-ss", f"{seg['start']:.3f}", "-t", f"{seg['length']:.3f}", "-i", str(sources[seg["source"]])]
    quality = ["-preset", "p5", "-rc", "vbr", "-cq", "20", "-b:v", "0"] if encoder == "h264_nvenc" else ["-preset", "fast", "-crf", "19"]
    command += ["-/filter_complex", "filter.txt", "-map", "[vout]", "-map", "[aout]", "-c:v", encoder, *quality, "-profile:v", "high",
                "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "story.mp4"]
    began = time.monotonic()
    result = run(command, cwd=str(output_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
    seconds = round(time.monotonic() - began, 1)
    problems, video = [], output_dir / "story.mp4"
    _, expected = item_offsets(plan)
    probe: dict[str, Any] = {}
    selected = sorted(set(re.findall(r"fontselect: \((.+?), \d+, \d+\) -> ([^,]+),", result.stderr or "")))
    if result.returncode != 0:
        problems.append("ffmpeg failed: " + (result.stderr or "")[-600:])
    else:
        raw = run([ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", str(video)],
                  capture_output=True, text=True)
        probe = json.loads(raw.stdout)
        if abs(float(probe["format"]["duration"]) - expected) > DURATION_TOLERANCE_SEC:
            problems.append(f"duration {probe['format']['duration']} differs from the plan {expected:.3f}")
        if "failed to find" in result.stderr or not selected:
            problems.append("a caption font was not found")
    clips = [i for i in plan["items"] if i["kind"] == "clip"]
    receipt = {
        "schema_version": RECEIPT_SCHEMA, "status": "failed" if problems else "succeeded", "problems": problems,
        "plan_sha256": _sha256(plan_path), "sources": {k: {"sha256": _sha256(p), "url": plan["sources"][k].get("url")} for k, p in sources.items()},
        "fonts": selected, "encoder": encoder, "render_seconds": seconds, "expected_duration": round(expected, 3), "probe": probe,
        "counts": {"streams": len({plan["sources"][i["source"]].get("url") for i in clips}), "clips": len(clips),
                   "cards": len(plan["items"]) - len(clips), "captions": sum(len(i.get("captions") or []) for i in clips),
                   "zooms": sum(len(i.get("zooms") or []) for i in clips)},
        "card_sound": bool(plan.get("card_sound")),
        "video_sha256": None if problems else _sha256(video),
        "readback_only": "no editorial, rights, production or publishing approval is implied",
    }
    (output_dir / "story_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return receipt
