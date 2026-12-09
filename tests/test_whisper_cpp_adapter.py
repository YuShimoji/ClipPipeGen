"""INT-05: whisper.cpp STT adapter and transcribe-audio --engine whisper-cpp."""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import pytest

from src.cli import transcribe_audio
from src.integrations.stt import whisper_cpp_adapter as wc
from src.pipeline.transcript import validate_transcript


@pytest.fixture(autouse=True)
def _isolate_installed_tools(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide real installs (LOCALAPPDATA tools dir, env overrides, PATH) so results do not depend on this machine."""

    import shutil

    from src.integrations.bg_removal import rembg_adapter as _rembg
    from src.integrations.stt import whisper_cpp_adapter as _wc

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path_factory.mktemp("empty_localappdata")))
    monkeypatch.delenv(_wc.ENV_BINARY, raising=False)
    monkeypatch.delenv(_rembg.ENV_BINARY, raising=False)
    monkeypatch.delenv("U2NET_HOME", raising=False)
    hidden = set(_wc.BINARY_NAMES) | {"rembg", "rembg.exe"}
    real_which = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None if name in hidden else real_which(name, *a, **k))


def _wav(path: Path, *, seconds: float = 6.0, rate: int = 16000) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))
    return path


def _tools(tmp_path: Path) -> tuple[Path, Path]:
    binary = tmp_path / "tools" / "whisper-cli.exe"
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b"fake")
    (binary.parent / wc.INSTALL_RECEIPT).write_text(
        json.dumps({"release_tag": "v1.8.2", "sha256": "abc"}), encoding="utf-8"
    )
    model = tmp_path / "models" / "ggml-large-v3-turbo-q5_0.bin"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"model")
    return binary, model


WHISPER_JSON = {
    "model": {"type": "large"},
    "result": {"language": "ja"},
    "transcription": [
        {
            "offsets": {"from": 0, "to": 1800},
            "text": " こんにちは",
            "tokens": [
                {"text": "[_BEG_]", "p": 0.1},
                {"text": "こん", "p": 0.9},
                {"text": "にちは", "p": 0.7},
            ],
        },
        {"offsets": {"from": 1800, "to": 1800}, "text": "ゼロ長"},
        {"offsets": {"from": 2000, "to": 4000}, "text": "  "},
        {"offsets": {"from": 4000, "to": 5200}, "text": "ありがとう"},
        {"offsets": {"from": 5200, "to": 9000}, "text": "ありがとう"},
    ],
}


def _runner(payload: dict, calls: list, *, returncode: int = 0, write: bool = True):
    def runner(args, **kwargs):
        calls.append((list(args), kwargs))
        if write:
            base = Path(args[args.index("-of") + 1])
            base.with_suffix(".json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return subprocess.CompletedProcess(
            args, returncode, stdout="", stderr="whisper_init: loading\nerror: failed to read audio\n"
        )

    return runner


def test_segments_use_offsets_drop_empty_and_clip_to_duration():
    segments, dropped = wc.segments_from_whisper_json(WHISPER_JSON, 6.0)
    assert [s["text"] for s in segments] == ["こんにちは", "ありがとう", "ありがとう"]
    assert segments[0]["confidence"] == 0.8
    assert segments[2]["end_seconds"] == 6.0
    assert dropped == 2
    assert wc.count_repeated_segments(segments) == 1


def test_transcribe_builds_japanese_command_and_reads_receipt(tmp_path: Path):
    binary, model = _tools(tmp_path)
    audio = _wav(tmp_path / "source.wav")
    calls: list = []
    result = wc.transcribe_whisper_cpp(
        source_audio_path=audio,
        model_path=model,
        language="ja-JP",
        whisper_cli=binary,
        threads=2,
        runner=_runner(WHISPER_JSON, calls),
    )
    args, kwargs = calls[0]
    assert args[args.index("-l") + 1] == "ja"
    assert "-ojf" in args and "-np" in args
    assert args[args.index("-t") + 1] == "2"
    assert "--vad" not in args
    assert kwargs["encoding"] == "utf-8"
    assert result.engine_version == "v1.8.2"
    assert result.params["detected_language"] == "ja"
    assert result.params["repeated_segment_count"] == 1
    assert any("no VAD model" in w for w in result.warnings)
    assert any("repetition" in w for w in result.warnings)


def test_vad_flags_and_preflight_failures(tmp_path: Path):
    binary, model = _tools(tmp_path)
    vad = tmp_path / "models" / "ggml-silero-v6.2.0.bin"
    vad.write_bytes(b"vad")
    audio = _wav(tmp_path / "source.wav")
    calls: list = []
    result = wc.transcribe_whisper_cpp(
        source_audio_path=audio, model_path=model, language="ja", whisper_cli=binary,
        vad_model_path=vad, initial_prompt="番長、団長、船長", runner=_runner(WHISPER_JSON, calls),
    )
    args = calls[0][0]
    assert args[args.index("-vm") + 1] == str(vad)
    assert args[args.index("--prompt") + 1] == "番長、団長、船長"
    assert result.params["initial_prompt"] == "番長、団長、船長"
    assert not any("no VAD model" in w for w in result.warnings)

    en_model = tmp_path / "models" / "ggml-base.en.bin"
    en_model.write_bytes(b"m")
    wav44 = _wav(tmp_path / "a44.wav", rate=44100, seconds=0.5)
    report = wc.preflight_whisper_cpp(
        source_audio_path=wav44, model_path=en_model, whisper_cli=tmp_path / "missing.exe", language="ja"
    )
    text = " ".join(report["issues"])
    assert not report["ok"]
    assert "whisper-cli not found" in text and "English-only" in text and "16 kHz" in text


def test_nonzero_exit_and_missing_json_are_errors(tmp_path: Path):
    binary, model = _tools(tmp_path)
    audio = _wav(tmp_path / "source.wav")
    with pytest.raises(wc.WhisperCppError, match="failed to read audio"):
        wc.transcribe_whisper_cpp(
            source_audio_path=audio, model_path=model, language="ja", whisper_cli=binary,
            runner=_runner(WHISPER_JSON, [], returncode=1),
        )
    with pytest.raises(wc.WhisperCppError, match="no JSON output"):
        wc.transcribe_whisper_cpp(
            source_audio_path=audio, model_path=model, language="ja", whisper_cli=binary,
            runner=_runner(WHISPER_JSON, [], write=False),
        )


def test_cli_engine_whisper_cpp_writes_valid_transcript(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    binary, model = _tools(tmp_path)
    audio = _wav(tmp_path / "source.wav")
    real = wc.transcribe_whisper_cpp

    def fake(**kwargs):
        return real(**kwargs, runner=_runner(WHISPER_JSON, []))

    monkeypatch.setattr(transcribe_audio, "transcribe_whisper_cpp", fake)
    output = tmp_path / "transcript.json"
    base = ["--episode-id", "ep_w", "--source-audio", str(audio), "--output", str(output),
            "--engine", "whisper-cpp", "--model", str(model), "--whisper-cli", str(binary)]
    assert transcribe_audio.run([*base, "--dry-run", "--format", "json"]) == 0
    assert not output.exists()
    assert transcribe_audio.run(base) == 0
    transcript = json.loads(output.read_text(encoding="utf-8"))
    assert validate_transcript(transcript) == []
    assert transcript["stt"]["engine"] == "whisper_cpp"
    assert transcript["stt"]["real_transcript"] is True
    assert len(transcript["segments"]) == 3

    # model 未指定は preflight 失敗で、他エンジンへフォールバックしない
    assert transcribe_audio.run(
        ["--episode-id", "ep_w", "--source-audio", str(audio), "--output", str(tmp_path / "t2.json"),
         "--engine", "whisper-cpp", "--whisper-cli", str(binary)]
    ) == 1
    assert not (tmp_path / "t2.json").exists()


def test_explicit_binary_path_is_not_replaced_by_other_installs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from src.integrations.bg_removal import rembg_adapter

    other = tmp_path / "other" / "whisper-cli.exe"
    other.parent.mkdir()
    other.write_bytes(b"exe")
    monkeypatch.setenv(wc.ENV_BINARY, str(other))
    monkeypatch.setenv(rembg_adapter.ENV_BINARY, str(other))
    assert wc.discover_whisper_cli(tmp_path / "missing.exe") is None
    assert wc.discover_whisper_cli(other) == other
    assert wc.discover_whisper_cli() == other
    assert rembg_adapter.discover_rembg(tmp_path / "missing.exe") is None
    assert rembg_adapter.discover_rembg() == other


def test_long_nearly_empty_segment_is_flagged_not_moved():
    segments = [
        {"start_seconds": 5.0, "end_seconds": 185.0, "text": "はいみなさんどうもこんばんは", "confidence": 0.9},
        {"start_seconds": 185.0, "end_seconds": 188.0, "text": "もぐもぐおかゆです", "confidence": 0.9},
        {"start_seconds": 188.0, "end_seconds": 230.0, "text": "あ" * 300, "confidence": 0.9},
    ]
    assert wc.flag_suspect_timing(segments) == 1
    assert segments[0]["review_status"] == "needs_fix"
    assert segments[0]["start_seconds"] == 5.0 and "suspect_timing" in segments[0]["notes"][0]
    assert "review_status" not in segments[1] and "review_status" not in segments[2]
