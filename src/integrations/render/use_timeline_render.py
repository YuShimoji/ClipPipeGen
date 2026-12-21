"""Render the current uses of a selection version back to back (stage one, unit 3a).

Takes the adopted source video and the synchronized source audio as two
inputs, trims each use's half-open source range from both, concatenates them
in use order, and writes ``rendered_video.mp4`` + ``subtitles.srt`` (the
edit_pack subtitles placed on the output timeline by ``use_timeline``) +
``render_receipt.json`` into the render directory. Subtitles are burned in
only with ``burn_in="srt"`` (FFmpeg's ``subtitles`` filter, diagnostic look).

The receipt records what was rendered (media SHA-256, uses, timeline,
subtitle readback) and a probe of the result: the decoded duration must match
the timeline within one frame plus encoder padding, or the render fails.
FFmpeg stays inside this integration module.
"""

from __future__ import annotations

import hashlib
import json
import platform
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

from . import render_core
from .ffmpeg_tiny import LIBASS_FONTSELECT_PATTERN

SETTINGS = render_core.EncodeSettings(preset="veryfast", crf=23, audio_sample_rate=48000, audio_channels=2)
DURATION_TOLERANCE_SEC = 0.10
RECIPE_FILENAME = "recipe.json"
# Sampled frames are compared as 64x36 grayscale; mean absolute difference at
# or below this counts as "the same picture" (encoder noise across builds).
FRAME_SAME_MAX_DIFF = 2.0
SIGNATURE_SIZE = (64, 36)


def recipe_sha256(*, media: dict[str, Any], uses: list[dict[str, Any]], segments: list[dict[str, Any]],
                  burn_in: str, audio_from: str = "adopted", subtitle_fonts: list[dict[str, Any]] | None = None) -> str:
    """Bind the render choices and any observed font identities, excluding local paths."""
    body = {
        "media": {role: media[role]["sha256"] for role in ("video", "audio")},
        "uses": [{"use_id": u["use_id"], "source_range": u["source_range"]} for u in uses],
        "subtitle_segments": [
            {k: seg.get(k) for k in ("subtitle_id", "use_id", "output_start", "output_end", "text")} for seg in segments
        ],
        "burn_in": burn_in,
        "audio_from": audio_from,
        "encode": {"preset": SETTINGS.preset, "crf": SETTINGS.crf, "audio_sample_rate": SETTINGS.audio_sample_rate},
    }
    if subtitle_fonts is not None:
        body["subtitle_fonts"] = subtitle_fonts
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def _subtitle_fonts(stderr: str) -> list[dict[str, Any]]:
    """Read every selected face, including those used for glyph fallback."""
    if "fontselect: failed to find" in stderr:
        return []
    selections = {}
    for match in LIBASS_FONTSELECT_PATTERN.finditer(stderr):
        selected = match["resolved"].strip()
        path = Path(selected)
        face = match["postscript"].strip()
        if not selected or not face or selected == "(null)" or face == "(null)":
            return []
        identity: dict[str, Any] = {
            "requested_family": match["requested"].strip(),
            "weight": int(match["weight"]),
            "italic": bool(int(match["italic"])),
            "postscript_name": face,
            "face_index": int(match["index"]),
        }
        if path.is_absolute():
            try:
                identity["file_sha256"] = _sha256(path)
            except OSError:
                return []
        else:
            # DirectWrite reports a face name instead of a filesystem path.
            identity["resolved_name"] = selected
        selections[json.dumps(identity, sort_keys=True)] = identity
    return [selections[key] for key in sorted(selections)]


def _burns_text(burn_in: str, segments: list[dict[str, Any]]) -> bool:
    return burn_in == "srt" and any(str(segment.get("text") or "").strip() for segment in segments)


def environment(ffmpeg: str, runner: Callable[..., Any]) -> dict[str, Any]:
    """What machine-side tools produced the output (for explaining a difference on replay)."""
    result = runner([ffmpeg, "-hide_banner", "-version"])
    first = (getattr(result, "stdout", "") or "").splitlines()[:1]
    return {"python": sys.version.split()[0], "platform": platform.platform(), "ffmpeg": first[0] if first else None}


def frame_signatures(video: Path, times: list[float], *, ffmpeg: str, runner: Callable[..., Any]) -> list[dict[str, Any]]:
    """Tiny grayscale fingerprints of the frames at ``times`` (hex of raw pixels)."""
    w, h = SIGNATURE_SIZE
    sigs = []
    for t in times:
        result = runner(
            [ffmpeg, "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
             "-vf", f"scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"],
            binary=True,
        )
        data = getattr(result, "stdout", b"") or b""
        sigs.append({"time": round(t, 3), "gray_hex": data.hex() if len(data) == w * h else None})
    return sigs


def sample_times(timeline: dict[str, Any]) -> list[float]:
    """Middle of every use plus just after every cut (where a wrong range shows first)."""
    times = []
    for row in timeline["uses"]:
        times.append(row["output_start"] + row["length"] / 2)
        if row["output_start"] > 0:
            times.append(row["output_start"] + min(0.2, row["length"] / 4))
    return sorted(round(t, 3) for t in times)


def compare_signatures(a: list[dict[str, Any]], b: list[dict[str, Any]]) -> dict[str, Any]:
    rows = []
    for x, y in zip(a, b):
        if not x.get("gray_hex") or not y.get("gray_hex"):
            rows.append({"time": x["time"], "mean_abs_diff": None})
            continue
        p, q = bytes.fromhex(x["gray_hex"]), bytes.fromhex(y["gray_hex"])
        rows.append({"time": x["time"], "mean_abs_diff": round(sum(abs(i - j) for i, j in zip(p, q)) / len(p), 3)})
    worst = max((r["mean_abs_diff"] for r in rows if r["mean_abs_diff"] is not None), default=None)
    same = len(a) == len(b) and all(r["mean_abs_diff"] is not None and r["mean_abs_diff"] <= FRAME_SAME_MAX_DIFF for r in rows)
    return {"frames": rows, "worst_mean_abs_diff": worst, "same_picture": same}


def write_srt(segments: list[dict[str, Any]], path: Path) -> None:
    lines = []
    for n, seg in enumerate(segments, start=1):
        lines += [str(n), f"{_srt_time(seg['output_start'])} --> {_srt_time(seg['output_end'])}", str(seg.get("text") or ""), ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def build_filters(timeline: dict[str, Any], *, srt_path: Path | None = None, audio_input: int = 1) -> str:
    filters: list[str] = []
    labels = []
    for index, row in enumerate(timeline["uses"]):
        start = render_core.format_seconds(row["source_start"])
        end = render_core.format_seconds(row["source_end"])
        label = str(index)
        filters.append(f"[0:v:0]trim=start={start}:end={end},setpts=PTS-STARTPTS[v{label}]")
        filters.append(f"[{audio_input}:a:0]atrim=start={start}:end={end},asetpts=PTS-STARTPTS[a{label}]")
        labels.append(label)
    filters.append(render_core.concat_filter(labels))
    if srt_path is not None:
        escaped = str(srt_path).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
        filters.append(f"[vcat]subtitles=filename='{escaped}',format=yuv420p[vout]")
    else:
        filters.append("[vcat]format=yuv420p[vout]")
    filters.append("[acat]aresample=48000[aout]")
    return render_core.join_filters(filters)


def render_uses(
    *,
    video_path: Path,
    audio_path: Path,
    media: dict[str, Any],
    uses: list[dict[str, Any]],
    timeline: dict[str, Any],
    subtitles: dict[str, Any],
    render_dir: Path,
    burn_in: str = "off",
    audio_from: str = "adopted",
    ffmpeg_path: str | None = None,
    ffprobe_path: str | None = None,
    run: Callable[..., Any] | None = None,
    expected_subtitle_fonts: list[dict[str, Any]] | None = None,
) -> int:
    """Render into ``render_dir``; returns 0 on success. Always writes a receipt."""
    runner = run or _default_runner
    ffmpeg = ffmpeg_path or shutil.which("ffmpeg") or "ffmpeg"
    ffprobe = ffprobe_path or shutil.which("ffprobe") or "ffprobe"
    segments = subtitles.get("segments") or []
    burns_text = _burns_text(burn_in, segments)
    srt = render_dir / "subtitles.srt"
    write_srt(segments, srt)
    script = render_dir / "filter_complex.txt"
    script.write_text(build_filters(timeline, srt_path=srt if burns_text else None, audio_input=0 if audio_from == "video" else 1), encoding="utf-8")
    video_out = render_dir / "rendered_video.mp4"
    encode_out = render_dir / "replay_candidate.mp4" if expected_subtitle_fonts is not None else video_out
    settings = replace(SETTINGS, leading=(*SETTINGS.leading, "-loglevel", "verbose", "-nostats")) if burns_text else SETTINGS
    subtitle_fonts = [] if burns_text else None

    def command(codec: str) -> list[str]:
        return render_core.encode_command(
            ffmpeg_path=ffmpeg,
            inputs=[video_path, audio_path],
            filter_script=script,
            output_path=encode_out,
            settings=settings,
            video_codec=codec,
        )

    def encode(cmd: list[str]) -> Any:
        nonlocal subtitle_fonts
        result = runner(cmd)
        if burns_text and result.returncode == 0:
            subtitle_fonts = _subtitle_fonts(result.stderr or "")
        return result

    codec, attempts = render_core.encode_with_fallback(build_command=command, video_path=encode_out, run=encode)
    font_problem = None
    if codec and expected_subtitle_fonts is not None:
        if not subtitle_fonts:
            font_problem = "subtitle font selection is missing or could not be verified on this machine"
        elif subtitle_fonts != expected_subtitle_fonts:
            font_problem = "subtitle font selection differs from the recipe (a recorded face changed or was replaced)"
        if font_problem:
            encode_out.unlink()
        else:
            encode_out.replace(video_out)
    probe = _probe(ffprobe, video_out, runner) if codec and not font_problem else None
    problems = []
    if font_problem:
        problems.append(font_problem)
    elif codec is None:
        problems.append("encode failed with every H.264 encoder")
    elif probe is None:
        problems.append("ffprobe could not read the output")
    else:
        if abs(probe["duration"] - timeline["output_duration"]) > DURATION_TOLERANCE_SEC:
            problems.append(f"output duration {probe['duration']:.3f}s differs from the timeline {timeline['output_duration']:.3f}s")
        if not probe["has_video"] or not probe["has_audio"]:
            problems.append("output lacks a video or an audio stream")
    recipe = {
        "schema_version": "clippipegen.use_timeline_recipe.v1",
        "recipe_sha256": recipe_sha256(media=media, uses=uses, segments=segments, burn_in=burn_in,
                                       audio_from=audio_from, subtitle_fonts=subtitle_fonts),
        "audio_from": audio_from,
        "media": {r: {k: media[r].get(k) for k in ("material_id", "sha256", "path")} for r in ("video", "audio")},
        "uses": [{"use_id": u["use_id"], "source_range": u["source_range"]} for u in uses],
        "subtitle_segments": segments,
        "burn_in": burn_in,
    }
    if subtitle_fonts is not None:
        recipe["subtitle_fonts"] = subtitle_fonts
    (render_dir / RECIPE_FILENAME).write_text(json.dumps(recipe, ensure_ascii=False, indent=2), encoding="utf-8")
    signatures = frame_signatures(video_out, sample_times(timeline), ffmpeg=ffmpeg, runner=runner) if not problems else []
    subtitle_receipt = {
        "burn_in": burn_in,
        "srt_path": srt.name,
        "srt_sha256": _sha256(srt),
        "checks": subtitles.get("checks"),
        "boundary_listen": subtitles.get("boundary_listen"),
    }
    if subtitle_fonts is not None:
        subtitle_receipt["font_selections"] = subtitle_fonts
    if font_problem:
        subtitle_receipt["font_replay_error"] = font_problem
    receipt = {
        "schema_version": "clippipegen.use_timeline_render.v1",
        "recipe_sha256": recipe["recipe_sha256"],
        "recipe_path": RECIPE_FILENAME,
        "environment": environment(ffmpeg, runner),
        "frame_signatures": signatures,
        "status": "failed" if problems else "succeeded",
        "problems": problems,
        "input": {
            "source_video": {"material_id": media["video"]["material_id"], "sha256": media["video"]["sha256"]},
            "source_audio": {"material_id": media["audio"]["material_id"], "sha256": media["audio"]["sha256"]},
        },
        "uses": [{"use_id": u["use_id"], "source_range": u["source_range"]} for u in uses],
        "timeline": timeline,
        "subtitles": subtitle_receipt,
        "encode": {"codec": codec, "attempts": attempts, "filter_script_sha256": _sha256(script)},
        "probe": probe,
        "readback_only": "no editorial, rights, production or publishing approval is implied",
    }
    (render_dir / "render_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if problems else 0


def _default_runner(cmd: list[str], binary: bool = False) -> Any:
    if binary:
        return subprocess.run(cmd, capture_output=True)
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace")


def _probe(ffprobe: str, path: Path, runner: Callable[..., Any]) -> dict[str, Any] | None:
    result = runner([ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path)])
    if getattr(result, "returncode", 1) != 0:
        return None
    try:
        data = json.loads(result.stdout)
        kinds = [s.get("codec_type") for s in data.get("streams") or []]
        return {"duration": float(data["format"]["duration"]), "has_video": "video" in kinds, "has_audio": "audio" in kinds}
    except (ValueError, KeyError, TypeError):
        return None


def _srt_time(value: float) -> str:
    ms = int(round(float(value) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replay(recipe_path: Path, *, base: Path, out_dir: Path, original_receipt: dict[str, Any] | None = None,
           ffmpeg_path: str | None = None, ffprobe_path: str | None = None, run: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Render a saved recipe again into ``out_dir`` and compare with the original output.

    Verdicts: ``identical_bytes`` (same MP4 bytes), ``same_picture`` (sampled
    frames, duration and subtitles match; bytes differ, e.g. another FFmpeg
    build), ``differs``, or ``cannot_replay`` (recipe altered, media missing or
    changed, or subtitle font identity unverified). Only reads the episode;
    writes nothing outside ``out_dir``.
    """
    runner = run or _default_runner
    ffmpeg = ffmpeg_path or shutil.which("ffmpeg") or "ffmpeg"
    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    media = recipe["media"]
    audio_from = recipe.get("audio_from", "adopted")
    expected_fonts = recipe.get("subtitle_fonts")
    if recipe_sha256(media=media, uses=recipe["uses"], segments=recipe["subtitle_segments"], burn_in=recipe["burn_in"],
                     audio_from=audio_from, subtitle_fonts=expected_fonts) != recipe.get("recipe_sha256"):
        return {"verdict": "cannot_replay", "reason": "recipe.json no longer matches its recipe_sha256"}
    if _burns_text(recipe["burn_in"], recipe["subtitle_segments"]) and not expected_fonts:
        return {"verdict": "cannot_replay", "reason": "recipe has no verified subtitle font identity; render the original selection again to capture it"}
    for role in ("video", "audio"):
        path = Path(media[role]["path"])
        path = path if path.is_absolute() else base / path
        if not path.is_file():
            return {"verdict": "cannot_replay", "reason": f"adopted {role} {media[role]['material_id']} is missing on this machine: {media[role]['path']}"}
        if _sha256(path) != media[role]["sha256"]:
            return {"verdict": "cannot_replay", "reason": f"adopted {role} {media[role]['material_id']} has different bytes on this machine"}
    from src.pipeline import use_timeline

    timeline = use_timeline.build_timeline(recipe["uses"])
    out_dir.mkdir(parents=True)
    code = render_uses(
        video_path=_abs(media["video"]["path"], base), audio_path=_abs(media["audio"]["path"], base), media=media,
        uses=recipe["uses"], timeline=timeline, subtitles={"segments": recipe["subtitle_segments"]},
        render_dir=out_dir, burn_in=recipe["burn_in"], audio_from=audio_from, ffmpeg_path=ffmpeg, ffprobe_path=ffprobe_path,
        run=runner, expected_subtitle_fonts=expected_fonts,
    )
    new = json.loads((out_dir / "render_receipt.json").read_text(encoding="utf-8"))
    font_problem = new["subtitles"].get("font_replay_error")
    if font_problem:
        return {"verdict": "cannot_replay", "reason": font_problem,
                "expected_subtitle_fonts": expected_fonts, "observed_subtitle_fonts": new["subtitles"]["font_selections"]}
    if code != 0:
        return {"verdict": "differs", "reason": "replay render failed", "problems": new.get("problems")}
    orig = original_receipt or {}
    original_video = recipe_path.parent / "rendered_video.mp4"
    result: dict[str, Any] = {
        "recipe_sha256": recipe["recipe_sha256"],
        "srt_same": (orig.get("subtitles") or {}).get("srt_sha256") == new["subtitles"]["srt_sha256"],
        "duration": {"original": (orig.get("probe") or {}).get("duration"), "replay": new["probe"]["duration"]},
        "environment": {"original": orig.get("environment"), "replay": new.get("environment")},
        "frames": compare_signatures(orig.get("frame_signatures") or [], new.get("frame_signatures") or []),
        "replay_dir": str(out_dir),
    }
    if original_video.is_file() and _sha256(original_video) == _sha256(out_dir / "rendered_video.mp4"):
        result["verdict"] = "identical_bytes"
    elif result["srt_same"] and result["frames"]["same_picture"] and result["duration"]["original"] is not None and abs(result["duration"]["original"] - result["duration"]["replay"]) <= DURATION_TOLERANCE_SEC:
        result["verdict"] = "same_picture"
    else:
        result["verdict"] = "differs"
    return result


def _abs(value: str, base: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base / path


def video_has_audio(video: Path, *, ffprobe_path: str | None = None) -> bool:
    ffprobe = ffprobe_path or shutil.which("ffprobe") or "ffprobe"
    result = _default_runner([ffprobe, "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(video)])
    return result.returncode == 0 and bool((result.stdout or "").strip())
