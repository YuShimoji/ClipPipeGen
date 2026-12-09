"""INT-02j: parse a time range for yt-dlp `--download-sections`."""

from __future__ import annotations

import re

_TIME = re.compile(r"^(?:(\d+):)?(?:(\d+):)?(\d+(?:\.\d+)?)$")


class SectionError(ValueError):
    """Raised when a --section value cannot be parsed."""


def parse_time(text: str) -> float:
    match = _TIME.match(text.strip())
    if not match:
        raise SectionError(f"invalid time {text!r}; use seconds, MM:SS, or HH:MM:SS")
    first, second, seconds = match.groups()
    if second is not None:
        hours, minutes = int(first), int(second)
    elif first is not None:
        hours, minutes = 0, int(first)
    else:
        hours, minutes = 0, 0
    value = hours * 3600 + minutes * 60 + float(seconds)
    return round(value, 3)


def parse_section(text: str) -> tuple[float, float]:
    """`START-END` (each seconds, MM:SS, or HH:MM:SS) -> (start, end) seconds."""

    if "-" not in text:
        raise SectionError(f"invalid section {text!r}; use START-END, e.g. 1:30-2:45")
    start_text, end_text = text.split("-", 1)
    start, end = parse_time(start_text), parse_time(end_text)
    if end <= start:
        raise SectionError(f"section end must be after start: {text!r}")
    return start, end


def to_ytdlp_section(start: float, end: float) -> str:
    return f"*{start:.3f}-{end:.3f}"


def section_readback(text: str | None) -> dict[str, float | str] | None:
    if not text:
        return None
    start, end = parse_section(text)
    return {
        "requested": text,
        "start_seconds": start,
        "end_seconds": end,
        "duration_seconds": round(end - start, 3),
        "yt_dlp_download_sections": to_ytdlp_section(start, end),
    }
