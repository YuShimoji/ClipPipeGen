"""Local whisper.cpp STT adapter (INT-05).

Runs the `whisper-cli` binary from ggml-org/whisper.cpp as a subprocess and
reads its full JSON output (`-ojf`). The repo does not ship the binary or the
ggml model: both are explicit local paths (or the default tools directory),
and a missing binary/model is a preflight failure, never a fallback to another
engine or to fixture data.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from src.integrations.stt.vosk_adapter import AudioInfo, VoskSttError, read_wav_info

PROVIDER = "whisper_cpp"
ENGINE = "whisper_cpp"
BINARY_NAMES = ("whisper-cli.exe", "whisper-cli")
ENV_BINARY = "CLIPPIPEGEN_WHISPER_CLI"
INSTALL_RECEIPT = "install_receipt.json"
REQUIRED_SAMPLE_RATE_HZ = 16000
DEFAULT_TIMEOUT_SECONDS = 6 * 60 * 60

Runner = Callable[..., subprocess.CompletedProcess]


class WhisperCppError(Exception):
    """Raised when whisper.cpp STT cannot run or returns unusable output."""


@dataclass
class WhisperCppResult:
    segments: list[dict[str, Any]]
    audio_info: AudioInfo
    engine_version: str
    model_readback: str
    params: dict[str, Any]
    warnings: list[str]


def default_tools_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "ClipPipeGen" / "tools" / "whisper.cpp"


def discover_whisper_cli(explicit: str | Path | None = None) -> Path | None:
    """Find whisper-cli: explicit path, env var, default tools dir, then PATH.

    An explicit path is never silently replaced by another binary: missing means None.
    """

    if explicit:
        return Path(explicit) if Path(explicit).is_file() else None
    candidates: list[Path] = []
    env_value = os.environ.get(ENV_BINARY)
    if env_value:
        candidates.append(Path(env_value))
    tools = default_tools_dir()
    for name in BINARY_NAMES:
        candidates.append(tools / name)
        candidates.extend(sorted(tools.glob(f"*/{name}")))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    for name in BINARY_NAMES:
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def model_language_issue(model_path: Path, language: str) -> str | None:
    """English-only ggml models (`*.en.bin`) cannot transcribe other languages."""

    primary = language.split("-")[0].lower()
    name = model_path.name.lower()
    if (".en." in name or name.endswith(".en.bin")) and primary != "en":
        return f"whisper.cpp model {model_path.name} is English-only but --language is {language}"
    return None


def preflight_whisper_cpp(
    *,
    source_audio_path: Path,
    model_path: Path | None,
    whisper_cli: str | Path | None = None,
    vad_model_path: Path | None = None,
    language: str = "ja",
) -> dict[str, Any]:
    issues: list[str] = []
    binary = discover_whisper_cli(whisper_cli)
    if binary is None:
        where = str(whisper_cli) if whisper_cli else f"{ENV_BINARY}, {default_tools_dir()}, PATH"
        issues.append(f"whisper-cli not found ({where}); install whisper.cpp or pass --whisper-cli")
    if model_path is None:
        issues.append("--model (ggml .bin path) is required for --engine whisper-cpp")
    elif not model_path.is_file():
        issues.append(f"whisper.cpp model file not found: {model_path}")
    else:
        language_issue = model_language_issue(model_path, language)
        if language_issue:
            issues.append(language_issue)
    if vad_model_path is not None and not vad_model_path.is_file():
        issues.append(f"VAD model file not found: {vad_model_path}")
    audio_info: AudioInfo | None = None
    try:
        audio_info = read_wav_info(source_audio_path)
        if audio_info.sample_rate_hz != REQUIRED_SAMPLE_RATE_HZ:
            issues.append(
                f"whisper.cpp input must be 16 kHz WAV (got {audio_info.sample_rate_hz} Hz); "
                "use fetch-source-audio, which writes 16 kHz mono source.wav"
            )
        if audio_info.sample_width_bytes != 2:
            issues.append("whisper.cpp input must be 16-bit PCM WAV")
    except VoskSttError as exc:
        issues.append(str(exc))
    return {
        "provider": PROVIDER,
        "whisper_cli": _slash(binary) if binary else None,
        "install_receipt": _read_install_receipt(binary) if binary else None,
        "model_path": _slash(model_path) if model_path else None,
        "vad_model_path": _slash(vad_model_path) if vad_model_path else None,
        "source_audio": _slash(source_audio_path),
        "audio": audio_info.to_dict() if audio_info else None,
        "ok": not issues,
        "issues": issues,
    }


def build_command(
    *,
    binary: Path,
    model_path: Path,
    source_audio_path: Path,
    output_base: Path,
    language: str,
    threads: int | None = None,
    vad_model_path: Path | None = None,
    initial_prompt: str | None = None,
) -> list[str]:
    command = [
        str(binary),
        "-m",
        str(model_path),
        "-f",
        str(source_audio_path),
        "-l",
        language.split("-")[0].lower(),
        "-ojf",
        "-of",
        str(output_base),
        "-np",
    ]
    if threads:
        command.extend(["-t", str(threads)])
    if vad_model_path is not None:
        command.extend(["--vad", "-vm", str(vad_model_path)])
    if initial_prompt:
        command.extend(["--prompt", initial_prompt])
    return command


def transcribe_whisper_cpp(
    *,
    source_audio_path: Path,
    model_path: Path,
    language: str,
    whisper_cli: str | Path | None = None,
    vad_model_path: Path | None = None,
    threads: int | None = None,
    initial_prompt: str | None = None,
    timeout_seconds: float | None = DEFAULT_TIMEOUT_SECONDS,
    runner: Runner = subprocess.run,
) -> WhisperCppResult:
    preflight = preflight_whisper_cpp(
        source_audio_path=source_audio_path,
        model_path=model_path,
        whisper_cli=whisper_cli,
        vad_model_path=vad_model_path,
        language=language,
    )
    if not preflight["ok"]:
        raise WhisperCppError("; ".join(preflight["issues"]))
    binary = Path(preflight["whisper_cli"])
    audio_info = read_wav_info(source_audio_path)
    if threads is None:
        threads = max(1, min(8, os.cpu_count() or 4))

    with tempfile.TemporaryDirectory(prefix="whisper_cpp_") as work:
        output_base = Path(work) / "whisper_out"
        command = build_command(
            binary=binary,
            model_path=model_path,
            source_audio_path=source_audio_path,
            output_base=output_base,
            language=language,
            threads=threads,
            vad_model_path=vad_model_path,
            initial_prompt=initial_prompt,
        )
        try:
            completed = runner(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            raise WhisperCppError(f"whisper-cli timed out after {timeout_seconds} s") from exc
        except OSError as exc:
            raise WhisperCppError(f"whisper-cli could not start: {exc}") from exc
        if completed.returncode != 0:
            raise WhisperCppError(
                f"whisper-cli exited with {completed.returncode}: {_last_line(completed.stderr)}"
            )
        json_path = output_base.with_suffix(".json")
        if not json_path.is_file():
            raise WhisperCppError(f"whisper-cli wrote no JSON output: {_last_line(completed.stderr)}")
        try:
            payload = json.loads(json_path.read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError as exc:
            raise WhisperCppError(f"whisper-cli JSON output is not valid JSON: {exc}") from exc

    segments, dropped = segments_from_whisper_json(payload, audio_info.duration_seconds)
    warnings: list[str] = []
    if not segments:
        warnings.append("whisper.cpp produced no transcript segments; downstream edit generation needs manual review")
    if vad_model_path is None:
        warnings.append(
            "no VAD model: whisper may repeat or invent text over long silence/music; review flagged segments"
        )
    repeats = count_repeated_segments(segments)
    suspect = flag_suspect_timing(segments)
    if suspect:
        warnings.append(
            f"{suspect} segment(s) are {SUSPECT_MIN_SECONDS:.0f} s or longer with almost no text; "
            "timing likely absorbed music/silence, marked needs_fix"
        )
    if repeats:
        warnings.append(f"{repeats} segment(s) repeat the previous text; possible whisper repetition loop")
    if dropped:
        warnings.append(f"{dropped} empty or out-of-range segment(s) dropped")

    receipt = preflight.get("install_receipt") or {}
    engine_version = str(receipt.get("release_tag") or receipt.get("version") or "unknown")
    model_readback = _slash(model_path)
    detected = (payload.get("result") or {}).get("language") if isinstance(payload, dict) else None
    return WhisperCppResult(
        segments=segments,
        audio_info=audio_info,
        engine_version=engine_version,
        model_readback=model_readback,
        params={
            "provider": PROVIDER,
            "language": language,
            "detected_language": detected,
            "model_path": model_readback,
            "model_sha256": _sha256(model_path),
            "model_type": ((payload.get("model") or {}).get("type") if isinstance(payload, dict) else None),
            "whisper_cli": _slash(binary),
            "whisper_cli_sha256": _sha256(binary),
            "install_receipt": receipt or None,
            "vad_model_path": _slash(vad_model_path) if vad_model_path else None,
            "threads": threads,
            "initial_prompt": initial_prompt or None,
            "command_flags": [part for part in command[1:] if part.startswith("-")],
            "confidence": "mean token probability (-ojf p), special tokens excluded",
            "source_format": audio_info.to_dict(),
            "repeated_segment_count": repeats,
            "suspect_timing_segment_count": suspect,
        },
        warnings=warnings,
    )


def segments_from_whisper_json(
    payload: Any, duration_seconds: float
) -> tuple[list[dict[str, Any]], int]:
    """Convert whisper.cpp `-oj`/`-ojf` output into transcript segments."""

    if not isinstance(payload, dict) or not isinstance(payload.get("transcription"), list):
        raise WhisperCppError("whisper-cli JSON has no transcription[] list")
    segments: list[dict[str, Any]] = []
    dropped = 0
    limit = duration_seconds + 1.0 if duration_seconds else None
    for item in payload["transcription"]:
        if not isinstance(item, dict):
            dropped += 1
            continue
        text = str(item.get("text") or "").strip()
        offsets = item.get("offsets") if isinstance(item.get("offsets"), dict) else {}
        try:
            start = float(offsets.get("from")) / 1000.0
            end = float(offsets.get("to")) / 1000.0
        except (TypeError, ValueError):
            dropped += 1
            continue
        if not text or end <= start or (limit is not None and start >= limit):
            dropped += 1
            continue
        if limit is not None:
            end = min(end, duration_seconds)
            if end <= start:
                dropped += 1
                continue
        segments.append(
            {
                "start_seconds": round(start, 3),
                "end_seconds": round(end, 3),
                "text": text,
                "confidence": _token_confidence(item.get("tokens")),
            }
        )
    return segments, dropped


SUSPECT_MIN_SECONDS = 30.0
SUSPECT_MAX_CHARS_PER_SECOND = 1.0


def flag_suspect_timing(segments: list[dict[str, Any]]) -> int:
    """Mark long, nearly empty segments as needs_fix.

    whisper (esp. after VAD skips music) can stretch one short utterance over minutes of
    song/silence, e.g. 14 chars spanning 5-185 s. The true start is unknown, so the segment
    is not moved; it is flagged for human review (export-transcript-review --status needs_fix).
    """

    flagged = 0
    for segment in segments:
        duration = segment["end_seconds"] - segment["start_seconds"]
        chars = len("".join(segment["text"].split()))
        if duration >= SUSPECT_MIN_SECONDS and chars / duration < SUSPECT_MAX_CHARS_PER_SECOND:
            segment["review_status"] = "needs_fix"
            segment.setdefault("notes", []).append(
                f"suspect_timing: {duration:.1f} s for {chars} chars; start/end may include music or silence"
            )
            flagged += 1
    return flagged


def count_repeated_segments(segments: list[dict[str, Any]]) -> int:
    repeats = 0
    for previous, current in zip(segments, segments[1:]):
        if current["text"] and current["text"] == previous["text"]:
            repeats += 1
    return repeats


def _token_confidence(tokens: Any) -> float | None:
    if not isinstance(tokens, list):
        return None
    values = [
        float(token["p"])
        for token in tokens
        if isinstance(token, dict)
        and isinstance(token.get("p"), (int, float))
        and not str(token.get("text") or "").startswith("[_")
    ]
    if not values:
        return None
    return round(sum(values) / len(values), 6)


def _read_install_receipt(binary: Path) -> dict[str, Any] | None:
    for directory in (binary.parent, binary.parent.parent):
        path = directory / INSTALL_RECEIPT
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return None
            return data if isinstance(data, dict) else None
    return None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _last_line(stderr: str | None) -> str:
    lines = [line.strip() for line in (stderr or "").splitlines() if line.strip()]
    for line in reversed(lines):
        if "error" in line.lower() or "failed" in line.lower():
            return line[:300]
    return lines[-1][:300] if lines else "(no stderr)"


def _slash(path: Path | str) -> str:
    return str(path).replace("\\", "/")
