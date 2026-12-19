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
import shutil
import subprocess
from pathlib import Path
from typing import Any, Callable

from . import render_core

SETTINGS = render_core.EncodeSettings(preset="veryfast", crf=23, audio_sample_rate=48000, audio_channels=2)
DURATION_TOLERANCE_SEC = 0.10


def write_srt(segments: list[dict[str, Any]], path: Path) -> None:
    lines = []
    for n, seg in enumerate(segments, start=1):
        lines += [str(n), f"{_srt_time(seg['output_start'])} --> {_srt_time(seg['output_end'])}", str(seg.get("text") or ""), ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def build_filters(timeline: dict[str, Any], *, srt_path: Path | None = None) -> str:
    filters: list[str] = []
    labels = []
    for index, row in enumerate(timeline["uses"]):
        start = render_core.format_seconds(row["source_start"])
        end = render_core.format_seconds(row["source_end"])
        label = str(index)
        filters.append(f"[0:v:0]trim=start={start}:end={end},setpts=PTS-STARTPTS[v{label}]")
        filters.append(f"[1:a:0]atrim=start={start}:end={end},asetpts=PTS-STARTPTS[a{label}]")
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
    ffmpeg_path: str | None = None,
    ffprobe_path: str | None = None,
    run: Callable[..., Any] | None = None,
) -> int:
    """Render into ``render_dir``; returns 0 on success. Always writes a receipt."""
    runner = run or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, errors="replace"))
    ffmpeg = ffmpeg_path or shutil.which("ffmpeg") or "ffmpeg"
    ffprobe = ffprobe_path or shutil.which("ffprobe") or "ffprobe"
    srt = render_dir / "subtitles.srt"
    write_srt(subtitles.get("segments") or [], srt)
    script = render_dir / "filter_complex.txt"
    script.write_text(build_filters(timeline, srt_path=srt if burn_in == "srt" else None), encoding="utf-8")
    video_out = render_dir / "rendered_video.mp4"

    def command(codec: str) -> list[str]:
        return render_core.encode_command(
            ffmpeg_path=ffmpeg,
            inputs=[video_path, audio_path],
            filter_script=script,
            output_path=video_out,
            settings=SETTINGS,
            video_codec=codec,
        )

    codec, attempts = render_core.encode_with_fallback(build_command=command, video_path=video_out, run=runner)
    probe = _probe(ffprobe, video_out, runner) if codec else None
    problems = []
    if codec is None:
        problems.append("encode failed with every H.264 encoder")
    elif probe is None:
        problems.append("ffprobe could not read the output")
    else:
        if abs(probe["duration"] - timeline["output_duration"]) > DURATION_TOLERANCE_SEC:
            problems.append(f"output duration {probe['duration']:.3f}s differs from the timeline {timeline['output_duration']:.3f}s")
        if not probe["has_video"] or not probe["has_audio"]:
            problems.append("output lacks a video or an audio stream")
    receipt = {
        "schema_version": "clippipegen.use_timeline_render.v1",
        "status": "failed" if problems else "succeeded",
        "problems": problems,
        "input": {
            "source_video": {"material_id": media["video"]["material_id"], "sha256": media["video"]["sha256"]},
            "source_audio": {"material_id": media["audio"]["material_id"], "sha256": media["audio"]["sha256"]},
        },
        "uses": [{"use_id": u["use_id"], "source_range": u["source_range"]} for u in uses],
        "timeline": timeline,
        "subtitles": {
            "burn_in": burn_in,
            "srt_path": srt.name,
            "srt_sha256": _sha256(srt),
            "checks": subtitles.get("checks"),
            "boundary_listen": subtitles.get("boundary_listen"),
        },
        "encode": {"codec": codec, "attempts": attempts, "filter_script_sha256": _sha256(script)},
        "probe": probe,
        "readback_only": "no editorial, rights, production or publishing approval is implied",
    }
    (render_dir / "render_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if problems else 0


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
