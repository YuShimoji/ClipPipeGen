"""ED-14 synchronized multi-participant camera director.

Two commands share this module:

``sync_multicam`` decodes each participant's recording to PCM with FFmpeg and
asks ``src.pipeline.multicam_sync`` for the offset of every recording against
a reference. The result names each media file by SHA-256 so a later render
cannot silently use other bytes.

``build_multicam_director`` takes a plan of segments in event time (the
reference recording's clock), picks one participant's camera and one audio
owner per segment, maps event time to each file through the measured offsets,
and renders one MP4 with a "<name>視点" label per segment. The output
directory carries ``run_manifest.json`` with ``final_video`` and
``timeline_ir.json``, so the generic editorial recorder (ED-19,
``record-decision --kind editorial``) binds a verdict to the exact video.

Nothing here downloads media, accepts content, clears rights, or publishes.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from array import array
from pathlib import Path
from typing import Any, Callable, Mapping

from src.integrations.render import render_core
from src.integrations.render.ffmpeg_tiny import (
    TinyRenderError,
    discover_ffmpeg,
    discover_ffprobe,
    probe_media,
)
from src.pipeline import multicam_sync

PLAN_SCHEMA = "clippipegen.ed14.multicam_plan.v1"
SOURCES_SCHEMA = "clippipegen.ed14.multicam_sources.v1"
TIMELINE_SCHEMA = "clippipegen.ed14.multicam_timeline.v1"
MANIFEST_SCHEMA = "clippipegen.ed14.multicam_manifest.v1"
ARTIFACT_ID_RE = re.compile(r"^clip-[a-z0-9][a-z0-9-]+-v[0-9]+-[0-9]{3}$")
SOURCE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
OUTPUT_WIDTH = 1920
OUTPUT_HEIGHT = 1080
OUTPUT_FPS = 30
MIN_SEGMENT_SECONDS = 1.0
DURATION_TOLERANCE_SECONDS = 0.35
DEFAULT_LABEL_FONT = "Yu Gothic UI"
DEFAULT_LABEL_FONT_SIZE = 46
DEFAULT_LABEL_ALIGNMENT = 7
DEFAULT_LABEL_MARGIN_L = 40
DEFAULT_LABEL_MARGIN_R = 40
DEFAULT_LABEL_MARGIN_V = 36
FINAL_VIDEO = "final.mp4"
ENCODE_SETTINGS = render_core.EncodeSettings(
    preset="fast",
    crf=19,
    audio_bitrate="192k",
    audio_sample_rate=48000,
    audio_channels=2,
)
CAPABILITY_BOUNDARIES = {
    "human_editorial_acceptance": False,
    "rights_clearance": False,
    "production_readiness": False,
    "publication_or_upload": False,
}


class MulticamDirectorError(ValueError):
    def __init__(self, stage: str, message: str):
        super().__init__(message)
        self.stage = stage


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path, stage: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise MulticamDirectorError(stage, f"{path} not found") from None
    except ValueError as exc:
        raise MulticamDirectorError(stage, f"{path} is not JSON: {exc}") from None
    if not isinstance(data, dict):
        raise MulticamDirectorError(stage, f"{path} must hold a JSON object")
    return data


def _resolve(base: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base / path


def _tool(found: tuple[str | None, str | None], name: str) -> str:
    path, _source = found
    if not path:
        raise MulticamDirectorError("preflight", f"{name} not found")
    return path


def ffmpeg_pcm_reader(media: Mapping[str, Path], ffmpeg_path: str) -> multicam_sync.PcmReader:
    """Reader that decodes ``[start, start+length)`` of each file to 8 kHz mono PCM."""

    def read(source_id: str, start: float, length: float) -> array:
        command = [
            ffmpeg_path, "-v", "error", "-ss", f"{start:.3f}", "-t", f"{length:.3f}",
            "-i", str(media[source_id]), "-vn", "-ac", "1", "-ar", str(multicam_sync.SAMPLE_RATE),
            "-f", "s16le", "-",
        ]
        result = subprocess.run(command, capture_output=True, timeout=600)
        if result.returncode != 0:
            raise MulticamDirectorError(
                "decode", f"ffmpeg could not decode {source_id} at {start:.1f}s (exit {result.returncode})"
            )
        samples = array("h")
        samples.frombytes(result.stdout[: len(result.stdout) // 2 * 2])
        return samples

    return read


# ---------------------------------------------------------------- sync


def sync_multicam(
    *,
    sources_path: Path,
    output_path: Path,
    ffmpeg_path: str | None = None,
    ffprobe_path: str | None = None,
    base_dir: Path | None = None,
    thresholds: multicam_sync.SyncThresholds = multicam_sync.SyncThresholds(),
) -> dict[str, Any]:
    """Measure offsets for the recordings listed in ``sources_path``."""

    base = base_dir or Path.cwd()
    if output_path.exists():
        raise MulticamDirectorError("output", f"{output_path} already exists; choose a new path")
    spec = _read_json(sources_path, "sources")
    if spec.get("schema_version") != SOURCES_SCHEMA:
        raise MulticamDirectorError("sources", f"schema_version must be {SOURCES_SCHEMA}")
    entries = spec.get("sources")
    if not isinstance(entries, list) or len(entries) < 2:
        raise MulticamDirectorError("sources", "at least two sources are required")
    ffmpeg = _tool(discover_ffmpeg(ffmpeg_path=ffmpeg_path), "ffmpeg")
    ffprobe = _tool(discover_ffprobe(ffprobe_path=ffprobe_path), "ffprobe")

    media: dict[str, Path] = {}
    measured: list[dict[str, Any]] = []
    described: dict[str, dict[str, Any]] = {}
    for entry in entries:
        source_id = str(entry.get("source_id", ""))
        if not SOURCE_ID_RE.match(source_id):
            raise MulticamDirectorError("sources", f"invalid source_id {source_id!r}")
        path = _resolve(base, str(entry.get("media_path", "")))
        if not path.is_file():
            raise MulticamDirectorError("sources", f"{source_id}: media not found at {path}")
        try:
            probe = probe_media(input_path=path, ffprobe_path=ffprobe)
        except TinyRenderError as exc:
            raise MulticamDirectorError("probe", f"{source_id}: {exc}") from None
        duration = probe.metadata.get("duration_seconds")
        if not duration or not probe.metadata["stream_counts"]["audio"]:
            raise MulticamDirectorError("probe", f"{source_id}: needs a duration and an audio stream")
        media[source_id] = path
        measured.append(
            {
                "source_id": source_id,
                "duration_seconds": float(duration),
                "start_hint_epoch": entry.get("start_hint_epoch"),
            }
        )
        described[source_id] = {
            "label": entry.get("label") or source_id,
            "media_path": str(entry.get("media_path")),
            "media_sha256": sha256_file(path),
            "duration_seconds": round(float(duration), 3),
            "source_url": entry.get("source_url"),
            "start_hint_epoch": entry.get("start_hint_epoch"),
        }

    reference = str(spec.get("reference_source_id") or measured[0]["source_id"])
    try:
        result = multicam_sync.estimate_offsets(
            measured,
            reference_id=reference,
            reader=ffmpeg_pcm_reader(media, ffmpeg),
            thresholds=thresholds,
        )
    except multicam_sync.MulticamSyncError as exc:
        raise MulticamDirectorError("sync", str(exc)) from None
    for source in result["sources"]:
        source.update(described[source["source_id"]])
    result["event"] = spec.get("event") or {}
    result["sources_spec_sha256"] = sha256_file(sources_path)
    result["capability_boundaries"] = dict(CAPABILITY_BOUNDARIES)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


# ---------------------------------------------------------------- plan


def parse_label_style(plan: Mapping[str, Any]) -> dict[str, Any]:
    """Validate optional ``label_style`` fields from a multicam plan."""

    raw = plan.get("label_style")
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise MulticamDirectorError("plan", "label_style must be a JSON object")

    font_family = str(raw.get("font_family") or plan.get("label_font_family") or DEFAULT_LABEL_FONT).strip()
    if not font_family:
        raise MulticamDirectorError("plan", "label_style.font_family must not be empty")

    def _int_field(name: str, default: int, minimum: int, maximum: int) -> int:
        value = raw.get(name, default)
        if isinstance(value, bool) or not isinstance(value, int) or not (minimum <= value <= maximum):
            raise MulticamDirectorError("plan", f"label_style.{name} must be an integer in {minimum}..{maximum}")
        return value

    return {
        "font_family": font_family,
        "font_size": _int_field("font_size", DEFAULT_LABEL_FONT_SIZE, 12, 160),
        "alignment": _int_field("alignment", DEFAULT_LABEL_ALIGNMENT, 1, 9),
        "margin_l": _int_field("margin_l", DEFAULT_LABEL_MARGIN_L, 0, OUTPUT_WIDTH),
        "margin_r": _int_field("margin_r", DEFAULT_LABEL_MARGIN_R, 0, OUTPUT_WIDTH),
        "margin_v": _int_field("margin_v", DEFAULT_LABEL_MARGIN_V, 0, OUTPUT_HEIGHT),
    }


def validate_plan(plan: dict[str, Any], sync: dict[str, Any]) -> list[dict[str, Any]]:
    """Check the plan against the sync result; return segments with file times."""

    if plan.get("schema_version") != PLAN_SCHEMA:
        raise MulticamDirectorError("plan", f"schema_version must be {PLAN_SCHEMA}")
    artifact_id = str(plan.get("artifact_id", ""))
    if not ARTIFACT_ID_RE.match(artifact_id):
        raise MulticamDirectorError("plan", f"artifact_id {artifact_id!r} must look like clip-<name>-v1-001")
    parse_label_style(plan)
    if sync.get("schema_version") != multicam_sync.SCHEMA_VERSION:
        raise MulticamDirectorError("sync", "sync file has an unknown schema_version")
    sources = {str(s["source_id"]): s for s in sync.get("sources", [])}
    usable = {sid for sid, s in sources.items() if s.get("status") in {"reference", "aligned"}}

    segments = plan.get("segments")
    if not isinstance(segments, list) or not segments:
        raise MulticamDirectorError("plan", "segments must be a non-empty list")
    seen: set[str] = set()
    previous_out = None
    resolved: list[dict[str, Any]] = []
    output_cursor = 0.0
    for index, segment in enumerate(segments):
        where = f"segments[{index}]"
        segment_id = str(segment.get("segment_id") or "")
        if not segment_id or segment_id in seen:
            raise MulticamDirectorError("plan", f"{where}: segment_id missing or repeated")
        seen.add(segment_id)
        try:
            event_in = float(segment["event_in_seconds"])
            event_out = float(segment["event_out_seconds"])
        except (KeyError, TypeError, ValueError):
            raise MulticamDirectorError("plan", f"{where}: event_in_seconds/event_out_seconds required") from None
        if event_out - event_in < MIN_SEGMENT_SECONDS:
            raise MulticamDirectorError("plan", f"{where}: shorter than {MIN_SEGMENT_SECONDS}s")
        if previous_out is not None and event_in < previous_out - 1e-6:
            raise MulticamDirectorError("plan", f"{where}: overlaps or goes back before the previous segment")
        previous_out = event_out
        view = str(segment.get("view", ""))
        audio = str(segment.get("audio") or view)
        for role, source_id in (("view", view), ("audio", audio)):
            if source_id not in sources:
                raise MulticamDirectorError("plan", f"{where}: {role} {source_id!r} is not in the sync file")
            if source_id not in usable:
                raise MulticamDirectorError(
                    "plan", f"{where}: {role} {source_id!r} is not aligned (status {sources[source_id].get('status')})"
                )
        timing: dict[str, dict[str, float]] = {}
        for role, source_id in (("view", view), ("audio", audio)):
            offset = float(sources[source_id].get("offset_seconds") or 0.0)
            file_in = event_in - offset
            file_out = event_out - offset
            duration = float(sources[source_id]["duration_seconds"])
            if file_in < 0 or file_out > duration + 1e-6:
                raise MulticamDirectorError(
                    "plan",
                    f"{where}: {role} {source_id} needs {file_in:.2f}-{file_out:.2f}s but the file is 0-{duration:.2f}s",
                )
            timing[role] = {"source_in_seconds": round(file_in, 3), "source_out_seconds": round(file_out, 3)}
        length = event_out - event_in
        resolved.append(
            {
                "segment_id": segment_id,
                "event_in_seconds": event_in,
                "event_out_seconds": event_out,
                "view": view,
                "audio": audio,
                "label": str(segment.get("label") or sources[view].get("label") or view),
                "note": str(segment.get("note") or ""),
                "view_timing": timing["view"],
                "audio_timing": timing["audio"],
                "output_in_seconds": round(output_cursor, 3),
                "output_out_seconds": round(output_cursor + length, 3),
            }
        )
        output_cursor += length
    return resolved


# ---------------------------------------------------------------- render


def _ass_time(seconds: float) -> str:
    centis = int(round(seconds * 100))
    hours, rest = divmod(centis, 360000)
    minutes, rest = divmod(rest, 6000)
    secs, cs = divmod(rest, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def render_label_ass(
    segments: list[dict[str, Any]],
    font_family: str,
    *,
    font_size: int = DEFAULT_LABEL_FONT_SIZE,
    alignment: int = DEFAULT_LABEL_ALIGNMENT,
    margin_l: int = DEFAULT_LABEL_MARGIN_L,
    margin_r: int = DEFAULT_LABEL_MARGIN_R,
    margin_v: int = DEFAULT_LABEL_MARGIN_V,
) -> str:
    lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        f"PlayResX: {OUTPUT_WIDTH}",
        f"PlayResY: {OUTPUT_HEIGHT}",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: PovLabel,{font_family},{font_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,"
        f"-1,0,0,0,100,100,0,0,3,2,0,{alignment},{margin_l},{margin_r},{margin_v},1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for segment in segments:
        text = segment["label"].replace("{", "(").replace("}", ")").replace("\n", " ")
        lines.append(
            f"Dialogue: 0,{_ass_time(segment['output_in_seconds'])},"
            f"{_ass_time(segment['output_out_seconds'])},PovLabel,,0,0,0,,{text}"
        )
    return "\n".join(lines) + "\n"


def render_filter_graph(segments: list[dict[str, Any]], input_index: Mapping[str, int]) -> str:
    seconds = render_core.format_seconds
    filters: list[str] = []
    labels: list[str] = []
    for position, segment in enumerate(segments):
        label = str(position)
        view = segment["view_timing"]
        audio = segment["audio_timing"]
        filters.append(
            f"[{input_index[segment['view']]}:v:0]trim=start={seconds(view['source_in_seconds'])}"
            f":end={seconds(view['source_out_seconds'])},setpts=PTS-STARTPTS,"
            f"scale={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:force_original_aspect_ratio=decrease,"
            f"pad={OUTPUT_WIDTH}:{OUTPUT_HEIGHT}:(ow-iw)/2:(oh-ih)/2,fps={OUTPUT_FPS},setsar=1[v{label}]"
        )
        filters.append(
            f"[{input_index[segment['audio']]}:a:0]atrim=start={seconds(audio['source_in_seconds'])}"
            f":end={seconds(audio['source_out_seconds'])},asetpts=PTS-STARTPTS,"
            f"aresample=48000,aformat=channel_layouts=stereo[a{label}]"
        )
        labels.append(label)
    filters.append(render_core.concat_filter(labels))
    filters.append("[vcat]subtitles=labels.ass[vout]")
    filters.append("[acat]anull[aout]")
    return render_core.join_filters(filters)


def _payload(path: Path, folder: Path) -> dict[str, Any]:
    return {
        "path": path.relative_to(folder).as_posix(),
        "sha256": sha256_file(path),
        "byte_size": path.stat().st_size,
    }


def build_multicam_director(
    *,
    plan_path: Path,
    sync_path: Path,
    output_dir: Path,
    ffmpeg_path: str | None = None,
    ffprobe_path: str | None = None,
    base_dir: Path | None = None,
    run: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    base = base_dir or Path.cwd()
    if output_dir.exists():
        raise MulticamDirectorError("output", f"{output_dir} already exists; outputs are never overwritten")
    plan = _read_json(plan_path, "plan")
    sync = _read_json(sync_path, "sync")
    expected_sync = str(plan.get("sync_sha256") or "").lower()
    actual_sync = sha256_file(sync_path)
    if expected_sync != actual_sync:
        raise MulticamDirectorError("sync", "plan.sync_sha256 does not match the sync file")
    segments = validate_plan(plan, sync)

    sync_sources = {str(s["source_id"]): s for s in sync["sources"]}
    used = []
    for segment in segments:
        for source_id in (segment["view"], segment["audio"]):
            if source_id not in used:
                used.append(source_id)
    media: dict[str, Path] = {}
    for source_id in used:
        source = sync_sources[source_id]
        path = _resolve(base, str(source.get("media_path", "")))
        if not path.is_file():
            raise MulticamDirectorError("media", f"{source_id}: media not found at {path}")
        if sha256_file(path) != source.get("media_sha256"):
            raise MulticamDirectorError("media", f"{source_id}: media bytes differ from the sync measurement")
        media[source_id] = path.resolve()

    ffmpeg = _tool(discover_ffmpeg(ffmpeg_path=ffmpeg_path), "ffmpeg")
    ffprobe = _tool(discover_ffprobe(ffprobe_path=ffprobe_path), "ffprobe")
    staging = output_dir.with_name(output_dir.name + ".staging")
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    try:
        input_index = {source_id: index for index, source_id in enumerate(used)}
        label_style = parse_label_style(plan)
        (staging / "labels.ass").write_text(
            render_label_ass(
                segments,
                label_style["font_family"],
                font_size=label_style["font_size"],
                alignment=label_style["alignment"],
                margin_l=label_style["margin_l"],
                margin_r=label_style["margin_r"],
                margin_v=label_style["margin_v"],
            ),
            encoding="utf-8",
        )
        filter_script = staging / "filter_graph.txt"
        filter_script.write_text(render_filter_graph(segments, input_index), encoding="utf-8")
        video_path = staging / FINAL_VIDEO
        runner = run or (
            lambda command: subprocess.run(
                command, cwd=staging, capture_output=True, text=True, encoding="utf-8", errors="replace"
            )
        )
        codec, attempts = render_core.encode_with_fallback(
            build_command=lambda video_codec: render_core.encode_command(
                ffmpeg_path=ffmpeg,
                inputs=[media[source_id] for source_id in used],
                filter_script=Path(filter_script.name),
                output_path=Path(video_path.name),
                settings=ENCODE_SETTINGS,
                video_codec=video_codec,
            ),
            video_path=video_path,
            run=runner,
        )
        if codec is None:
            raise MulticamDirectorError("render", f"ffmpeg failed with every encoder: {attempts}")

        probe = probe_media(input_path=video_path, ffprobe_path=ffprobe).metadata
        expected = segments[-1]["output_out_seconds"]
        checks = {
            "resolution": probe.get("resolution") == f"{OUTPUT_WIDTH}x{OUTPUT_HEIGHT}",
            "has_audio": probe["stream_counts"]["audio"] == 1,
            "duration": abs(float(probe.get("duration_seconds") or 0) - expected) <= DURATION_TOLERANCE_SECONDS,
        }
        if not all(checks.values()):
            raise MulticamDirectorError("validate", f"rendered video failed checks: {checks} / {probe}")

        artifact_id = str(plan["artifact_id"])
        (staging / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        shutil.copyfile(sync_path, staging / "sync.json")
        timeline = {
            "schema_version": TIMELINE_SCHEMA,
            "artifact_id": artifact_id,
            "reference_source_id": sync.get("reference_source_id"),
            "sources": {
                source_id: {
                    "label": sync_sources[source_id].get("label"),
                    "source_url": sync_sources[source_id].get("source_url"),
                    "media_sha256": sync_sources[source_id].get("media_sha256"),
                    "offset_seconds": sync_sources[source_id].get("offset_seconds"),
                }
                for source_id in used
            },
            "segments": segments,
            "duration_seconds": expected,
        }
        (staging / "timeline_ir.json").write_text(
            json.dumps(timeline, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        video_sha = sha256_file(video_path)
        payloads = [
            _payload(staging / name, staging)
            for name in (FINAL_VIDEO, "labels.ass", "filter_graph.txt", "plan.json", "sync.json", "timeline_ir.json")
        ]
        manifest = {
            "schema_version": MANIFEST_SCHEMA,
            "feature_id": "ED-14",
            "artifact_id": artifact_id,
            "title": plan.get("title"),
            "final_video": {"path": FINAL_VIDEO, "sha256": video_sha},
            "media_readback": probe,
            "encoder": codec,
            "encode_attempts": attempts,
            "checks": checks,
            "segment_count": len(segments),
            "view_switch_count": sum(
                1 for a, b in zip(segments, segments[1:]) if a["view"] != b["view"]
            ),
            "payloads": payloads,
            "capability_boundaries": dict(CAPABILITY_BOUNDARIES),
        }
        (staging / "run_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        staging.rename(output_dir)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {
        "state": "rendered_pending_human_review",
        "artifact_id": artifact_id,
        "final_video": output_dir / FINAL_VIDEO,
        "final_video_sha256": video_sha,
        "duration_seconds": expected,
        "segment_count": len(segments),
        "view_switch_count": manifest["view_switch_count"],
        "output_dir": output_dir,
    }
