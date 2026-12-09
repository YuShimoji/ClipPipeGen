"""SH-12 shared render core.

The builders that turn a timeline into an MP4 (OUT-12 real video, OUT-13
editorial candidate, S1 common-context probe, S2 evidence-linked comparison,
persona-led stream digest, OUT-15 production render) used to each spell out
the same trim/concat filter segments, the same FFmpeg encode argument list and
the same H.264 encoder fallback loop. This module holds those pieces once.

Each builder keeps its own encode settings (preset, CRF, audio options) as an
``EncodeSettings`` value, so moving a builder onto the core does not change a
single argument of its FFmpeg command. The module imports no builder, so any
builder can depend on it without an import cycle.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

H264_ENCODER_FALLBACK = ("libx264", "libopenh264")
REVIEW_LOUDNORM = "loudnorm=I=-15:TP=-2.0:LRA=11"


@dataclass(frozen=True)
class EncodeSettings:
    """One builder's encode arguments, in the order FFmpeg receives them."""

    preset: str
    crf: int
    leading: tuple[str, ...] = ("-y", "-hide_banner")
    pre_video: tuple[str, ...] = ()
    video_options: tuple[str, ...] = ()
    post_pixel_format: tuple[str, ...] = ()
    audio_options: tuple[str, ...] = ()
    audio_bitrate: str = "192k"
    audio_sample_rate: int | None = None
    audio_channels: int | None = None
    shortest: bool = False
    pixel_format: str = "yuv420p"


def encode_command(
    *,
    ffmpeg_path: str,
    inputs: Sequence[str | Path],
    filter_script: Path,
    output_path: Path,
    settings: EncodeSettings,
    video_codec: str = "libx264",
    video_map: str = "[vout]",
    audio_map: str = "[aout]",
) -> list[str]:
    command = [ffmpeg_path, *settings.leading]
    for source in inputs:
        command.extend(["-i", str(source)])
    command.extend(
        ["-filter_complex_script", str(filter_script), "-map", video_map, "-map", audio_map]
    )
    command.extend(settings.pre_video)
    command.extend(["-c:v", video_codec, "-preset", settings.preset, "-crf", str(settings.crf)])
    command.extend(settings.video_options)
    command.extend(["-pix_fmt", settings.pixel_format])
    command.extend(settings.post_pixel_format)
    command.extend(["-c:a", "aac"])
    command.extend(settings.audio_options)
    command.extend(["-b:a", settings.audio_bitrate])
    if settings.audio_sample_rate is not None:
        command.extend(["-ar", str(settings.audio_sample_rate)])
    if settings.audio_channels is not None:
        command.extend(["-ac", str(settings.audio_channels)])
    if settings.shortest:
        command.append("-shortest")
    command.extend(["-movflags", "+faststart", str(output_path)])
    return command


def encode_with_fallback(
    *,
    build_command: Callable[[str], list[str]],
    video_path: Path,
    run: Callable[[list[str]], Any],
    codecs: Iterable[str] = H264_ENCODER_FALLBACK,
) -> tuple[str | None, list[dict[str, Any]]]:
    """Try each H.264 encoder in turn; return the one that produced the file.

    ``run`` executes a command and returns an object with ``returncode`` and
    ``stderr`` without raising on a non-zero exit. A failed attempt removes any
    partial output before the next encoder is tried.
    """

    attempts: list[dict[str, Any]] = []
    for codec in codecs:
        result = run(build_command(codec))
        passed = result.returncode == 0 and video_path.is_file()
        attempts.append(
            {
                "codec": codec,
                "status": "passed" if passed else "failed",
                "exit_code": result.returncode,
                "stderr_sha256": hashlib.sha256(
                    (result.stderr or "").encode("utf-8")
                ).hexdigest(),
            }
        )
        if passed:
            return codec, attempts
        if video_path.exists():
            video_path.unlink()
    return None, attempts


def format_seconds(value: float) -> str:
    """Shortest exact decimal for a filter time value (``1.5``, ``10``)."""

    return f"{float(value):.6f}".rstrip("0").rstrip(".")


def trim_segment_filters(
    *,
    input_index: int,
    start: str,
    end: str,
    label: str,
    video_chain: str = "",
    audio_chain: str = "",
) -> list[str]:
    """Video and audio trim filters for one source range, reset to zero PTS."""

    video_tail = f",{video_chain}" if video_chain else ""
    audio_tail = f",{audio_chain}" if audio_chain else ""
    return [
        f"[{input_index}:v:0]trim=start={start}:end={end},setpts=PTS-STARTPTS"
        f"{video_tail}[v{label}]",
        f"[{input_index}:a:0]atrim=start={start}:end={end},asetpts=PTS-STARTPTS"
        f"{audio_tail}[a{label}]",
    ]


def concat_filter(labels: Sequence[str], *, video_out: str = "vcat", audio_out: str = "acat") -> str:
    joined = "".join(f"[v{label}][a{label}]" for label in labels)
    return f"{joined}concat=n={len(labels)}:v=1:a=1[{video_out}][{audio_out}]"


def single_source_cut_filters(
    cuts: Sequence[dict[str, Any]],
    *,
    start_key: str = "source_in_seconds",
    end_key: str = "source_out_seconds",
    seconds: Callable[[float], str] = format_seconds,
) -> list[str]:
    """Trim every cut of one input (index 0) and concatenate them in order."""

    filters: list[str] = []
    labels = [str(index) for index in range(len(cuts))]
    for label, cut in zip(labels, cuts):
        filters.extend(
            trim_segment_filters(
                input_index=0,
                start=seconds(float(cut[start_key])),
                end=seconds(float(cut[end_key])),
                label=label,
            )
        )
    filters.append(concat_filter(labels))
    return filters


def join_filters(filters: Sequence[str], *, trailing_newline: bool = True) -> str:
    text = ";\n".join(filters)
    return text + "\n" if trailing_newline else text
