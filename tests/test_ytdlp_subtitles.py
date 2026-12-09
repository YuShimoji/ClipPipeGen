"""INT-02i: yt-dlp subtitle track fetch adapter and fetch-source-subtitles CLI."""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import pytest

from src.cli import fetch_source_subtitles, import_subtitle_track
from src.integrations.asset_fetch import yt_dlp_subtitles
from src.pipeline.material_ledger import audit_ledger, load_ledger


def _info(manual: dict | None = None, auto: dict | None = None) -> dict:
    def fmt(keys):
        return {k: [{"ext": "json3", "name": f"name-{k}"}, {"ext": "vtt"}] for k in keys}

    return {
        "id": "VID",
        "duration": 120.0,
        "subtitles": fmt(manual or []),
        "automatic_captions": fmt(auto or []),
    }


def _json3(rolling: bool) -> dict:
    events = [
        {"tStartMs": 0, "dDurationMs": 2000, "segs": [{"utf8": "もしもし"}]},
        {"tStartMs": 1500, "dDurationMs": 2000, "segs": [{"utf8": "はい"}]},
    ]
    if rolling:
        events.insert(1, {"tStartMs": 1490, "dDurationMs": 10, "aAppend": 1, "segs": [{"utf8": "\n"}]})
    return {"events": events}


def _runner(info: dict, track_payload: dict, calls: list):
    def runner(args, *, capture_output, text, timeout):
        calls.append(list(args))
        if args[-1] == "--version":
            return subprocess.CompletedProcess(args, 0, stdout="2026.12.06\n", stderr="")
        if "-J" in args:
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(info), stderr="")
        out_template = args[args.index("-o") + 1]
        key = args[args.index("--sub-langs") + 1].strip("^$").replace("\\", "")
        path = Path(out_template.replace("%(ext)s", f"{key}.json3"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(track_payload, ensure_ascii=False), encoding="utf-8")
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    return runner


def test_listing_separates_manual_and_auto_and_drops_live_chat():
    info = _info(manual=["ja", "en"], auto=["ja-orig", "ja", "ja-en", "en"])
    info["subtitles"]["live_chat"] = [{"ext": "json"}]
    listing = yt_dlp_subtitles.parse_track_listing(info)
    assert sorted(listing.manual) == ["en", "ja"]
    assert "live_chat" not in listing.manual
    assert listing.summary("ja")["auto_track_keys_for_language"] == ["ja", "ja-orig"]


@pytest.mark.parametrize(
    "manual, auto, prefer, expected",
    [
        (["ja"], ["ja-orig"], "manual", ("ja", "manual")),
        (["ja"], ["ja-orig"], "auto", ("ja-orig", "auto")),
        ([], ["ja", "ja-orig", "ja-en"], "manual", ("ja-orig", "auto")),
        ([], ["ja", "ja-en"], "manual", ("ja", "auto")),
        (["ja-JP"], [], "manual", ("ja-JP", "manual")),
    ],
)
def test_choose_track_order(manual, auto, prefer, expected):
    listing = yt_dlp_subtitles.parse_track_listing(_info(manual=manual, auto=auto))
    choice = yt_dlp_subtitles.choose_track(listing, language="ja", prefer=prefer)
    assert (choice.key, choice.caption_kind) == expected


def test_choose_track_only_modes_do_not_fall_back():
    listing = yt_dlp_subtitles.parse_track_listing(_info(manual=[], auto=["ja-en"]))
    with pytest.raises(yt_dlp_subtitles.YtDlpSubtitleError, match="no manual json3"):
        yt_dlp_subtitles.choose_track(listing, language="ja", prefer="manual")
    listing = yt_dlp_subtitles.parse_track_listing(_info(manual=[], auto=["ja-orig"]))
    with pytest.raises(yt_dlp_subtitles.YtDlpSubtitleError):
        yt_dlp_subtitles.choose_track(listing, language="ja", prefer="manual-only")


def test_fetch_downloads_one_json3_with_anchored_lang_and_no_media(tmp_path: Path):
    calls: list = []
    result = yt_dlp_subtitles.fetch_subtitle_track(
        source_url="https://www.youtube.com/watch?v=VID&token=secret",
        output_dir=tmp_path / "subs",
        yt_dlp_path="fake-ytdlp",
        runner=_runner(_info(manual=[], auto=["ja-orig", "ja-en"]), _json3(True), calls),
    )
    assert result.choice.key == "ja-orig" and result.choice.caption_kind == "auto"
    assert result.output_path.name == "source_subtitles.ja-orig.json3"
    assert result.event_count == 3
    download = calls[-1]
    assert "--write-auto-subs" in download and "--skip-download" in download
    assert download[download.index("--sub-langs") + 1] == "^ja-orig$"
    assert download[download.index("--sub-format") + 1] == "json3"
    assert all("token=secret" not in c["summary"] for c in result.commands)
    assert any("ASR" in w for w in result.warnings)


def test_fetch_refuses_existing_outputs_and_reports_yt_dlp_error(tmp_path: Path):
    out = tmp_path / "subs"
    out.mkdir()
    (out / "source_subtitles.ja.json3").write_text("{}", encoding="utf-8")
    with pytest.raises(yt_dlp_subtitles.YtDlpSubtitleError, match="refusing"):
        yt_dlp_subtitles.fetch_subtitle_track(
            source_url="https://example.test/v",
            output_dir=out,
            yt_dlp_path="fake-ytdlp",
            runner=_runner(_info(manual=["ja"]), _json3(False), []),
        )

    def failing(args, *, capture_output, text, timeout):
        if args[-1] == "--version":
            return subprocess.CompletedProcess(args, 0, stdout="2026.12.06\n", stderr="")
        return subprocess.CompletedProcess(
            args, 1, stdout="", stderr="ERROR: [youtube] VID: Video unavailable\n"
        )

    with pytest.raises(yt_dlp_subtitles.YtDlpSubtitleError, match="Video unavailable"):
        yt_dlp_subtitles.fetch_subtitle_track(
            source_url="https://example.test/v",
            output_dir=tmp_path / "other",
            yt_dlp_path="fake-ytdlp",
            runner=failing,
        )


def _write_wav(path: Path, seconds: float = 4.0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(seconds * 16000))


def test_cli_registers_subtitle_track_and_import_reads_kind_from_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    episode = Path("episodes") / "ep_subs"
    episode.mkdir(parents=True)
    (episode / "rights_manifest.json").write_text(
        json.dumps({"episode_id": "ep_subs", "compliance_check": {"status": "pending"}}),
        encoding="utf-8",
    )
    real_fetch = yt_dlp_subtitles.fetch_subtitle_track

    def fake_fetch(**kwargs):
        return real_fetch(
            **kwargs,
            runner=_runner(_info(manual=[], auto=["ja-orig"]), _json3(True), []),
        )

    monkeypatch.setattr(yt_dlp_subtitles, "fetch_subtitle_track", fake_fetch)
    rc = fetch_source_subtitles.run(
        ["--episode-id", "ep_subs", "--source-url", "https://www.youtube.com/watch?v=VID",
         "--material-id", "subs_auto", "--yt-dlp-path", "fake-ytdlp"]
    )
    assert rc == 0
    ledger = load_ledger(episode / "material_ledger.json")
    entry = ledger["materials"][0]
    assert entry["kind"] == "subtitle_track"
    assert entry["subkind"] == "youtube_json3_auto"
    assert entry["intended_uses"] == ["transcript_source"]
    assert entry["subtitle_track"]["caption_kind"] == "auto"
    assert audit_ledger(ledger, base_dir=Path(".")) == []
    receipt = json.loads((episode / "materials" / "subs_auto" / "fetch_receipt.json").read_text(encoding="utf-8"))
    assert receipt["media_downloaded"] is False
    assert receipt["chosen_track"]["key"] == "ja-orig"
    assert receipt["rights_snapshot"]["hard_gate"] is False

    # 同じ material id は --force なしでは上書きしない
    assert fetch_source_subtitles.run(
        ["--episode-id", "ep_subs", "--source-url", "https://www.youtube.com/watch?v=VID",
         "--material-id", "subs_auto", "--yt-dlp-path", "fake-ytdlp"]
    ) == 1

    # 取込は台帳の caption_kind（auto）を使い、終了時刻を切る
    ledger["materials"].append(
        {"id": "src_audio", "kind": "source_audio", "file_path": "episodes/ep_subs/a.wav"}
    )
    _write_wav(episode / "a.wav")
    (episode / "material_ledger.json").write_text(json.dumps(ledger), encoding="utf-8")
    rc = import_subtitle_track.run(
        ["--episode-id", "ep_subs", "--material-ledger", str(episode / "material_ledger.json"),
         "--material-id", "src_audio", "--subtitle-material-id", "subs_auto",
         "--output", str(episode / "transcript.json")]
    )
    assert rc == 0
    transcript = json.loads((episode / "transcript.json").read_text(encoding="utf-8"))
    assert transcript["stt"]["params"]["caption_kind"] == "auto"
    assert transcript["segments"][0]["end_seconds"] == 1.5
    assert {s["review_status"] for s in transcript["segments"]} == {"unreviewed"}

    # --subtitle-track と --subtitle-material-id は同時に使えない
    assert import_subtitle_track.run(
        ["--episode-id", "ep_subs", "--material-ledger", str(episode / "material_ledger.json"),
         "--material-id", "src_audio", "--subtitle-material-id", "subs_auto",
         "--subtitle-track", "x.json3", "--output", str(episode / "t2.json")]
    ) == 1
