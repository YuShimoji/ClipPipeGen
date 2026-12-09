"""Capture one still frame from a registered source_video (INT-03).

FFmpeg stays inside the asset_fetch integration. The frame is a PNG used as
the original for background removal; it is not a render or an encode of the
episode video.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

from src.integrations.asset_fetch.ffmpeg_audio import discover_ffmpeg, last_error_line

COMMAND_TIMEOUT_SECONDS = 120


class FrameCaptureError(Exception):
    """Raised when FFmpeg cannot capture the requested frame."""


def build_frame_command(ffmpeg: str, video: Path, at_seconds: float, output: Path) -> list[str]:
    return [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel",
        "error",
        "-ss",
        f"{at_seconds:.3f}",
        "-i",
        str(video),
        "-frames:v",
        "1",
        "-y",
        str(output),
    ]


def capture_frame(
    *,
    video: Path,
    at_seconds: float,
    output: Path,
    ffmpeg_path: str | None = None,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
) -> dict[str, object]:
    if at_seconds < 0:
        raise FrameCaptureError("--at must be >= 0 seconds")
    if not video.is_file():
        raise FrameCaptureError(f"source video not found: {video}")
    ffmpeg, source = discover_ffmpeg(ffmpeg_path=ffmpeg_path)
    if not ffmpeg:
        raise FrameCaptureError("ffmpeg not found (use --ffmpeg-path, CLIPPIPE_FFMPEG, or PATH)")
    output.parent.mkdir(parents=True, exist_ok=True)
    command = build_frame_command(ffmpeg, video, at_seconds, output)
    try:
        result = runner(command, capture_output=True, text=True, timeout=COMMAND_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        raise FrameCaptureError(f"ffmpeg could not run: {exc}") from exc
    if result.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
        output.unlink(missing_ok=True)
        detail = last_error_line(result.stderr) or (result.stderr or "").strip()[-200:] or "no output frame"
        raise FrameCaptureError(
            f"ffmpeg frame capture failed at {at_seconds:.3f}s (exit {result.returncode}): {detail}"
        )
    return {
        "ffmpeg_path": ffmpeg,
        "ffmpeg_path_source": source,
        "at_seconds": round(at_seconds, 3),
        "command_flags": [part for part in command[1:] if part.startswith("-")],
    }
