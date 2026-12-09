"""ED-10: subtitle track import / transcript alignment tests."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

from src.pipeline.cut_generation import generate_cut_candidates
from src.pipeline.edit_pack import build_skeleton, save_edit_pack
from src.pipeline.nle_export import export_csv_cut_list
from src.pipeline.subtitle_generation import generate_subtitle_drafts
from src.pipeline.subtitle_import import import_subtitle_track_transcript
from src.pipeline.transcript import build_transcript, save_transcript, validate_transcript


REPO_ROOT = Path(__file__).resolve().parent.parent


def test_import_youtube_json3_builds_transcript_with_alignment_readback():
    base = _base_transcript()
    payload = {
        "events": [
            {
                "tStartMs": 100,
                "dDurationMs": 900,
                "segs": [{"utf8": "\u200bもしもし？\nはじめです！"}],
            },
            {
                "tStartMs": 1500,
                "dDurationMs": 1000,
                "segs": [{"utf8": "体育館裏で待ってます！！"}],
            },
            {
                "tStartMs": 2400,
                "dDurationMs": 800,
                "segs": [{"utf8": "なんて？？"}],
            },
            {
                "tStartMs": 7000,
                "dDurationMs": 1000,
                "segs": [{"utf8": "Vosk が拾っていない公式字幕"}],
            },
            {"tStartMs": 9000, "dDurationMs": 500, "segs": [{"utf8": "   "}]},
        ]
    }

    result = import_subtitle_track_transcript(
        base_transcript=base,
        subtitle_payload=payload,
        subtitle_track_path="episodes/ep/source_subs/test.ja.json3",
        reviewed_by="codex:test",
    )

    transcript = result.transcript
    assert result.imported_segment_count == 4
    assert result.skipped_event_count == 1
    assert result.aligned_segment_count == 3
    assert result.unaligned_segment_count == 1
    assert result.overlapping_segment_count == 1
    assert validate_transcript(transcript) == []
    assert transcript["episode_id"] == "ep_sub_import"
    assert transcript["source_audio"]["material_id"] == "src_audio_001"
    assert transcript["stt"]["engine"] == "subtitle_track"
    assert transcript["stt"]["provider"] == "youtube_subtitles"
    assert transcript["stt"]["real_transcript"] is True
    assert transcript["review"]["status"] == "needs_review"
    assert transcript["review"]["reviewed_by"] == "codex:test"
    assert transcript["segments"][0]["text"] == "もしもし？ はじめです！"
    assert transcript["segments"][0]["review_status"] == "accepted"
    assert "aligned_base_segment_id=seg_base_001" in " ".join(
        transcript["segments"][0]["notes"]
    )
    assert "no_base_segment_overlap" in " ".join(transcript["segments"][-1]["notes"])


def test_import_subtitle_track_cli_dry_run_does_not_write(tmp_path: Path):
    base_path = tmp_path / "base_transcript.json"
    track_path = tmp_path / "track.json3"
    output_path = tmp_path / "imported_transcript.json"
    save_transcript(_base_transcript(), base_path)
    track_path.write_text(json.dumps(_simple_json3(), ensure_ascii=False), encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.cli.main",
            "import-subtitle-track",
            "--base-transcript",
            str(base_path),
            "--subtitle-track",
            str(track_path),
            "--output",
            str(output_path),
            "--reviewed-by",
            "codex:test",
            "--dry-run",
            "--format",
            "json",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["dry_run"] is True
    assert payload["imported_segment_count"] == 3
    assert payload["schema_ok"] is True
    assert not output_path.exists()


def test_imported_subtitle_track_flows_to_subtitles_and_nle_warning(tmp_path: Path):
    episode_dir = tmp_path / "episodes" / "ep_sub_import"
    episode_dir.mkdir(parents=True)
    transcript_result = import_subtitle_track_transcript(
        base_transcript=_base_transcript(),
        subtitle_payload=_simple_json3(),
        subtitle_track_path=episode_dir / "source_subs" / "track.ja.json3",
        reviewed_by="codex:test",
    )
    transcript = transcript_result.transcript
    transcript_path = episode_dir / "transcript.json"
    save_transcript(transcript, transcript_path)

    edit_pack = build_skeleton(
        "ep_sub_import",
        rights_manifest_path=str(episode_dir / "rights_manifest.json").replace("\\", "/"),
        material_ledger_path=str(episode_dir / "material_ledger.json").replace("\\", "/"),
    )
    cut_result = generate_cut_candidates(
        edit_pack,
        transcript,
        target_duration_seconds=2.0,
        min_duration_seconds=0.5,
        max_duration_seconds=5.0,
        max_candidates=2,
        select_generated=True,
    )
    subtitle_result = generate_subtitle_drafts(
        cut_result.edit_pack,
        transcript,
        selected_cuts_only=True,
    )
    edit_pack_path = episode_dir / "edit_pack.json"
    save_edit_pack(subtitle_result.edit_pack, edit_pack_path)

    export = export_csv_cut_list(
        edit_pack_path=edit_pack_path,
        output_dir=episode_dir / "exports" / "ed10",
        transcript_path=transcript_path,
        base_dir=tmp_path,
    )
    rows = list(csv.DictReader(export["csv_path"].open("r", encoding="utf-8")))
    warnings = " | ".join(export["manifest"]["warnings"])

    assert subtitle_result.subtitle_source_type == "imported_subtitle_track"
    assert subtitle_result.edit_pack["subtitles"][0]["source_type"] == "imported_subtitle_track"
    assert rows[0]["transcript_provider"] == "youtube_subtitles"
    assert rows[0]["transcript_engine"] == "subtitle_track"
    assert rows[0]["transcript_real"] == "true"
    assert "subtitle track transcript review.status is needs_review" in warnings
    assert "real STT transcript review.status" not in warnings


def _base_transcript() -> dict:
    return build_transcript(
        "ep_sub_import",
        source_audio_path="episodes/ep_sub_import/materials/src_audio_001/source.wav",
        material_id="src_audio_001",
        source_audio_sha256="sha",
        source_audio_duration_seconds=10.0,
        source_audio_sample_rate_hz=16000,
        source_audio_channels=1,
        language="ja",
        stt_engine="vosk",
        stt_provider="vosk",
        stt_model="_tmp/stt_models/vosk-model-small-ja-0.22",
        segments=[
            {
                "id": "seg_base_001",
                "start_seconds": 0.0,
                "end_seconds": 2.0,
                "text": "base one",
            },
            {
                "id": "seg_base_002",
                "start_seconds": 2.2,
                "end_seconds": 3.0,
                "text": "base two",
            },
        ],
        real_transcript=True,
    )


def _simple_json3() -> dict:
    return {
        "events": [
            {"tStartMs": 0, "dDurationMs": 1000, "segs": [{"utf8": "もしもし？"}]},
            {"tStartMs": 1200, "dDurationMs": 1000, "segs": [{"utf8": "はじめです！"}]},
            {"tStartMs": 2600, "dDurationMs": 700, "segs": [{"utf8": "なんて？？"}]},
        ]
    }


def test_import_without_base_transcript_uses_source_audio_readback():
    result = import_subtitle_track_transcript(
        base_transcript=None,
        episode_id="ep_sub_only",
        source_audio={
            "path": "episodes/ep_sub_only/materials/src_audio/source.wav",
            "material_id": "src_audio",
            "sha256": "a" * 64,
            "duration_seconds": 4.0,
            "sample_rate_hz": 16000,
            "channels": 1,
        },
        subtitle_payload=_simple_json3(),
        subtitle_track_path="episodes/ep_sub_only/source_subs/x.ja.json3",
    )
    assert result.schema_issues == []
    assert result.alignment_mode == "none"
    assert result.imported_segment_count == 3
    assert (result.aligned_segment_count, result.unaligned_segment_count) == (0, 0)
    transcript = result.transcript
    assert transcript["episode_id"] == "ep_sub_only"
    assert transcript["source_audio"]["material_id"] == "src_audio"
    assert transcript["stt"]["engine"] == "subtitle_track"
    assert transcript["stt"]["params"]["alignment_mode"] == "none"
    assert transcript["stt"]["params"]["base_transcript_segment_count"] is None
    assert any("no base transcript" in w for w in result.warnings)
    assert not any("did not align" in w for w in result.warnings)


def _write_wav(path: Path, seconds: float = 1.0, rate: int = 16000) -> None:
    import wave

    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(seconds * rate))


def _run_import_cli(args: list[str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "src.cli.main", "import-subtitle-track", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        env={**__import__("os").environ, "PYTHONPATH": str(REPO_ROOT)},
    )


def test_import_subtitle_track_cli_reads_source_audio_from_ledger(tmp_path: Path):
    from src.pipeline.material_ledger import compute_sha256

    episode = tmp_path / "episodes" / "ep_sub_only"
    wav = episode / "materials" / "src_audio" / "source.wav"
    _write_wav(wav, seconds=3.5)
    ledger = {
        "schema_version": "v1",
        "episode_id": "ep_sub_only",
        "materials": [
            {
                "id": "src_audio",
                "kind": "source_audio",
                "file_path": "episodes/ep_sub_only/materials/src_audio/source.wav",
                "hash_sha256": compute_sha256(wav),
            }
        ],
    }
    ledger_path = episode / "material_ledger.json"
    ledger_path.write_text(json.dumps(ledger), encoding="utf-8")
    track_path = episode / "source_subs" / "x.ja.json3"
    track_path.parent.mkdir(parents=True)
    track_path.write_text(json.dumps(_simple_json3(), ensure_ascii=False), encoding="utf-8")
    output_path = episode / "transcript.json"

    common = ["--subtitle-track", str(track_path), "--output", str(output_path), "--format", "json"]
    result = _run_import_cli(
        ["--episode-id", "ep_sub_only", "--material-ledger", str(ledger_path),
         "--material-id", "src_audio", *common],
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["alignment_mode"] == "none"
    assert payload["base_transcript"] is None
    assert payload["material_id"] == "src_audio"
    saved = json.loads(output_path.read_text(encoding="utf-8"))
    assert validate_transcript(saved) == []
    assert saved["source_audio"]["sha256"] == compute_sha256(wav)
    assert saved["source_audio"]["duration_seconds"] == 3.5
    assert saved["source_audio"]["sample_rate_hz"] == 16000

    # base transcript と台帳指定の併用、どちらも無い指定は失敗する
    both = _run_import_cli(
        ["--base-transcript", str(output_path), "--episode-id", "ep_sub_only",
         "--material-ledger", str(ledger_path), "--material-id", "src_audio",
         *common, "--force"],
        cwd=tmp_path,
    )
    assert both.returncode == 1
    neither = _run_import_cli([*common, "--force"], cwd=tmp_path)
    assert neither.returncode == 1

    # 台帳の hash と実ファイルがずれていれば取り込まない
    _write_wav(wav, seconds=1.0)
    stale = _run_import_cli(
        ["--episode-id", "ep_sub_only", "--material-ledger", str(ledger_path),
         "--material-id", "src_audio", *common, "--force"],
        cwd=tmp_path,
    )
    assert stale.returncode == 1
    assert "hash does not match" in stale.stderr


def _rolling_auto_json3() -> dict:
    # YouTube 自動字幕の形: 行は次の行がスクロールで消すまで残り、改行は aAppend event で届く
    return {
        "events": [
            {"tStartMs": 0, "dDurationMs": 4000, "wWinId": 1, "segs": [{"utf8": "[音楽]"}]},
            {"tStartMs": 1000, "dDurationMs": 5000, "wWinId": 1,
             "segs": [{"utf8": "みんな"}, {"utf8": "元気", "tOffsetMs": 300}]},
            {"tStartMs": 2990, "dDurationMs": 10, "wWinId": 1, "aAppend": 1, "segs": [{"utf8": "\n"}]},
            {"tStartMs": 3000, "dDurationMs": 4000, "wWinId": 1,
             "segs": [{"utf8": "[拍手]"}, {"utf8": "今日は"}, {"utf8": "雑談"}]},
            {"tStartMs": 5000, "dDurationMs": 3000, "wWinId": 1, "segs": [{"utf8": "やります"}]},
        ]
    }


def _ledgerless_import(payload: dict, **kwargs):
    return import_subtitle_track_transcript(
        base_transcript=None,
        episode_id="ep_auto",
        source_audio={"path": "a.wav", "material_id": "src_audio", "sha256": "b" * 64,
                      "duration_seconds": 10.0, "sample_rate_hz": 16000, "channels": 1},
        subtitle_payload=payload,
        subtitle_track_path="episodes/ep_auto/source_subs/auto.ja.json3",
        **kwargs,
    )


def test_auto_caption_track_is_detected_clipped_and_cleaned():
    result = _ledgerless_import(_rolling_auto_json3())
    assert result.schema_issues == []
    assert result.caption_kind == "auto"
    segments = result.transcript["segments"]
    assert [s["text"] for s in segments] == ["みんな元気", "今日は雑談", "やります"]
    assert [s["id"] for s in segments] == ["seg_000001", "seg_000002", "seg_000003"]
    # 終了時刻は次の行の開始で切られ、重なりが無くなる
    assert [(s["start_seconds"], s["end_seconds"]) for s in segments] == [
        (1.0, 3.0), (3.0, 5.0), (5.0, 8.0),
    ]
    assert result.overlapping_segment_count == 0
    assert result.end_clipped_count == 2
    assert "end_clipped_from=6.000" in segments[0]["notes"]
    # 効果音注記は notes へ移り、注記だけの event は落とす
    assert result.annotation_removed_count == 2
    assert "removed_caption_annotations=[拍手]" in segments[1]["notes"]
    # ASR なので segment は未レビューから始まる
    assert {s["review_status"] for s in segments} == {"unreviewed"}
    assert result.transcript["stt"]["params"]["caption_kind"] == "auto"
    assert any("auto caption (ASR) track" in w for w in result.warnings)


def test_manual_track_keeps_timing_and_accepted_default():
    result = _ledgerless_import(_simple_json3())
    assert result.caption_kind == "manual"
    assert result.end_clipped_count == 0
    assert {s["review_status"] for s in result.transcript["segments"]} == {"accepted"}
    forced = _ledgerless_import(_simple_json3(), caption_kind="auto")
    assert forced.caption_kind == "auto"
    assert {s["review_status"] for s in forced.transcript["segments"]} == {"unreviewed"}
