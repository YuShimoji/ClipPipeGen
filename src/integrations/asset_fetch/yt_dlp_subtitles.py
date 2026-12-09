"""yt-dlp subtitle-track fetch adapter for INT-02i.

This module is the only place that calls yt-dlp for subtitle tracks. It reads
the track list of one URL (``yt-dlp -J``), chooses one track for a language,
and downloads it as YouTube JSON3 without downloading media. Manual tracks
(``subtitles``) and YouTube auto captions (``automatic_captions``, ASR) are
told apart from the info JSON, not from file names, and the chosen kind is read
back so ``import-subtitle-track`` can treat auto captions as ASR.

Observed 2026-12-09: a short JP video with creator subtitles listed ``ja``
under ``subtitles``; four hololive talk-stream archives had no manual ``ja``
but listed ``ja`` (json3) under ``automatic_captions``.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Protocol

from . import ffmpeg_audio
from .yt_dlp_audio import scrub_url_for_readback
from .yt_dlp_video import discover_yt_dlp

PROVIDER = "yt-dlp"
RETRIEVAL_METHOD = "asset_fetch_yt_dlp_subtitles"
SOURCE_FORMAT = "json3"
OUTPUT_BASENAME = "source_subtitles"
PROBE_TIMEOUT_SECONDS = 120
DOWNLOAD_TIMEOUT_SECONDS = 300
VERSION_TIMEOUT_SECONDS = 15
PREFER_CHOICES = ("manual", "auto", "manual-only", "auto-only")


class YtDlpSubtitleError(Exception):
    """Raised when subtitle track discovery or download fails."""


class Runner(Protocol):
    def __call__(
        self,
        args: list[str],
        *,
        capture_output: bool,
        text: bool,
        timeout: int,
    ) -> subprocess.CompletedProcess[str]:
        ...


@dataclass(frozen=True)
class TrackChoice:
    key: str
    caption_kind: str  # "manual" | "auto"
    language: str
    formats: tuple[str, ...]
    name: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "caption_kind": self.caption_kind,
            "language": self.language,
            "formats": list(self.formats),
            "name": self.name,
        }


@dataclass(frozen=True)
class TrackListing:
    video_id: str | None
    duration_seconds: float | None
    manual: dict[str, tuple[str, ...]]
    auto: dict[str, tuple[str, ...]]
    names: dict[str, str] = field(default_factory=dict)

    def summary(self, language: str) -> dict[str, Any]:
        return {
            "video_id": self.video_id,
            "duration_seconds": self.duration_seconds,
            "manual_track_keys": sorted(self.manual),
            "auto_track_keys_for_language": sorted(
                k for k in self.auto if _matches_language(k, language)
            ),
            "auto_track_count": len(self.auto),
        }


@dataclass(frozen=True)
class SubtitleFetchResult:
    yt_dlp_path: str
    yt_dlp_path_source: str
    yt_dlp_version: str
    listing: TrackListing
    choice: TrackChoice
    output_path: Path
    byte_size: int
    event_count: int
    commands: list[dict[str, Any]]
    warnings: list[str]


def build_probe_command(yt_dlp_path: str, source_url: str) -> list[str]:
    return [yt_dlp_path, "--no-playlist", "--skip-download", "-J", source_url]


def build_download_command(
    yt_dlp_path: str,
    source_url: str,
    output_dir: Path,
    choice: TrackChoice,
) -> list[str]:
    write_flag = "--write-subs" if choice.caption_kind == "manual" else "--write-auto-subs"
    return [
        yt_dlp_path,
        "--no-playlist",
        "--skip-download",
        write_flag,
        "--sub-langs",
        _exact_lang_regex(choice.key),
        "--sub-format",
        SOURCE_FORMAT,
        "-o",
        f"{output_dir.as_posix()}/{OUTPUT_BASENAME}.%(ext)s",
        source_url,
    ]


def parse_track_listing(info: Mapping[str, Any]) -> TrackListing:
    """Read manual/auto track keys and their formats from ``yt-dlp -J`` output."""

    def tracks(section: Any) -> tuple[dict[str, tuple[str, ...]], dict[str, str]]:
        out: dict[str, tuple[str, ...]] = {}
        names: dict[str, str] = {}
        if not isinstance(section, Mapping):
            return out, names
        for key, entries in section.items():
            if not isinstance(entries, list):
                continue
            exts = tuple(
                str(e.get("ext"))
                for e in entries
                if isinstance(e, Mapping) and e.get("ext")
            )
            out[str(key)] = exts
            name = next(
                (e.get("name") for e in entries if isinstance(e, Mapping) and e.get("name")),
                None,
            )
            if name:
                names[str(key)] = str(name)
        return out, names

    manual, manual_names = tracks(info.get("subtitles"))
    manual.pop("live_chat", None)
    auto, auto_names = tracks(info.get("automatic_captions"))
    duration = info.get("duration")
    return TrackListing(
        video_id=str(info["id"]) if info.get("id") else None,
        duration_seconds=float(duration) if isinstance(duration, (int, float)) else None,
        manual=manual,
        auto=auto,
        names={**auto_names, **manual_names},
    )


def choose_track(listing: TrackListing, *, language: str, prefer: str) -> TrackChoice:
    """Choose one json3 track for ``language``.

    manual: exact key (``ja``) or a variant (``ja-JP``, ``ja-<id>``).
    auto: ``<lang>-orig`` (the original ASR track) before ``<lang>``. Keys such
    as ``ja-en`` are machine translations of another track and are not chosen.
    """
    if prefer not in PREFER_CHOICES:
        raise YtDlpSubtitleError(f"prefer must be one of {', '.join(PREFER_CHOICES)}")
    manual = _pick_manual(listing.manual, language)
    auto = _pick_auto(listing.auto, language)
    order: list[TrackChoice | None]
    if prefer == "manual":
        order = [manual, auto]
    elif prefer == "auto":
        order = [auto, manual]
    elif prefer == "manual-only":
        order = [manual]
    else:
        order = [auto]
    for candidate in order:
        if candidate is not None:
            return TrackChoice(
                key=candidate.key,
                caption_kind=candidate.caption_kind,
                language=language,
                formats=candidate.formats,
                name=listing.names.get(candidate.key),
            )
    raise YtDlpSubtitleError(
        f"no {prefer} json3 subtitle track for language {language!r}; "
        f"manual={sorted(listing.manual)} auto_for_language="
        f"{sorted(k for k in listing.auto if _matches_language(k, language))}"
    )


def fetch_subtitle_track(
    *,
    source_url: str,
    output_dir: str | Path,
    language: str = "ja",
    prefer: str = "manual",
    yt_dlp_path: str | Path | None = None,
    runner: Runner = subprocess.run,
    env: Mapping[str, str] | None = None,
) -> SubtitleFetchResult:
    """List tracks, choose one, and download it as json3 into ``output_dir``."""
    if not source_url.startswith(("http://", "https://")):
        raise YtDlpSubtitleError("source_url must be an http(s) URL")
    resolved, source = discover_yt_dlp(yt_dlp_path=yt_dlp_path, env=env)
    if resolved is None:
        raise YtDlpSubtitleError("yt-dlp not found via --yt-dlp-path, CLIPPIPE_YTDLP, or PATH")
    version = _read_version(resolved, runner=runner)
    out_dir = Path(output_dir)
    existing = _existing_outputs(out_dir)
    if existing:
        raise YtDlpSubtitleError(
            "output_dir already contains source_subtitles.* files; refusing to download: "
            + ", ".join(sorted(p.name for p in existing))
        )

    commands: list[dict[str, Any]] = []
    probe_cmd = build_probe_command(resolved, source_url)
    probe = _run(probe_cmd, runner=runner, timeout=PROBE_TIMEOUT_SECONDS, what="track listing")
    commands.append({"summary": _summary(probe_cmd), "exit_code": probe.returncode})
    try:
        info = json.loads(probe.stdout or "")
    except json.JSONDecodeError as exc:
        raise YtDlpSubtitleError(f"yt-dlp -J output was not JSON: {exc}") from exc
    if not isinstance(info, Mapping):
        raise YtDlpSubtitleError("yt-dlp -J output was not a JSON object")
    listing = parse_track_listing(info)
    choice = choose_track(listing, language=language, prefer=prefer)
    if SOURCE_FORMAT not in choice.formats:
        raise YtDlpSubtitleError(
            f"track {choice.key!r} has no {SOURCE_FORMAT} format (formats={list(choice.formats)})"
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    download_cmd = build_download_command(resolved, source_url, out_dir, choice)
    download = _run(download_cmd, runner=runner, timeout=DOWNLOAD_TIMEOUT_SECONDS, what="download")
    commands.append({"summary": _summary(download_cmd), "exit_code": download.returncode})

    produced = _existing_outputs(out_dir)
    if len(produced) != 1:
        for path in produced:
            path.unlink(missing_ok=True)
        raise YtDlpSubtitleError(
            f"expected one source_subtitles.*.{SOURCE_FORMAT} file, found {len(produced)}"
        )
    output = produced[0]
    try:
        payload = json.loads(output.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        output.unlink(missing_ok=True)
        raise YtDlpSubtitleError(f"downloaded subtitle track is not valid JSON: {exc}") from exc
    events = payload.get("events") if isinstance(payload, Mapping) else None
    if not isinstance(events, list):
        output.unlink(missing_ok=True)
        raise YtDlpSubtitleError("downloaded subtitle track has no events[]")

    warnings = ["subtitle track fetch is not subtitle design, rights, or publish acceptance"]
    if choice.caption_kind == "auto":
        warnings.append(
            "auto caption (YouTube ASR) track: text needs review before use as subtitles"
        )
    return SubtitleFetchResult(
        yt_dlp_path=resolved,
        yt_dlp_path_source=source or "unknown",
        yt_dlp_version=version,
        listing=listing,
        choice=choice,
        output_path=output,
        byte_size=output.stat().st_size,
        event_count=len(events),
        commands=commands,
        warnings=warnings,
    )


def _pick_manual(tracks: Mapping[str, tuple[str, ...]], language: str) -> TrackChoice | None:
    if language in tracks:
        return TrackChoice(language, "manual", language, tracks[language])
    variants = sorted(k for k in tracks if k.startswith(f"{language}-"))
    if variants:
        return TrackChoice(variants[0], "manual", language, tracks[variants[0]])
    return None


def _pick_auto(tracks: Mapping[str, tuple[str, ...]], language: str) -> TrackChoice | None:
    for key in (f"{language}-orig", language):
        if key in tracks:
            return TrackChoice(key, "auto", language, tracks[key])
    return None


def _matches_language(key: str, language: str) -> bool:
    return key == language or key == f"{language}-orig"


def _exact_lang_regex(key: str) -> str:
    # --sub-langs takes regexes; anchor so "ja" does not also match "ja-en".
    escaped = "".join("\\" + c if c in ".^$*+?()[]{}|\\" else c for c in key)
    return f"^{escaped}$"


def _existing_outputs(out_dir: Path) -> list[Path]:
    if not out_dir.exists():
        return []
    return sorted(
        p
        for p in out_dir.iterdir()
        if p.is_file()
        and p.name.startswith(f"{OUTPUT_BASENAME}.")
        and p.name.endswith(f".{SOURCE_FORMAT}")
    )


def _run(
    command: list[str], *, runner: Runner, timeout: int, what: str
) -> subprocess.CompletedProcess[str]:
    try:
        result = runner(command, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        raise YtDlpSubtitleError(f"yt-dlp {what} failed before exit code: {exc}") from exc
    if result.returncode != 0:
        digest = ffmpeg_audio.build_stderr_digest(result.stderr)
        error_line = ffmpeg_audio.last_error_line(result.stderr)
        raise YtDlpSubtitleError(
            f"yt-dlp {what} failed: exit_code={result.returncode}; "
            f"stderr_sha256={digest['sha256']}"
            + (f"; {error_line}" if error_line else "")
        )
    return result


def _read_version(yt_dlp_path: str, *, runner: Runner) -> str:
    result = _run([yt_dlp_path, "--version"], runner=runner, timeout=VERSION_TIMEOUT_SECONDS, what="version check")
    first = (result.stdout or "").strip().splitlines()
    return first[0] if first else "unknown"


def _summary(command: list[str]) -> str:
    parts = []
    for part in command:
        if part.startswith(("http://", "https://")):
            parts.append("<url>")
        else:
            parts.append(part.replace("\\", "/"))
    return " ".join(parts)


def scrubbed_url(source_url: str) -> str | None:
    return scrub_url_for_readback(source_url)
