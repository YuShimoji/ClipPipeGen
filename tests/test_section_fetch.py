"""INT-02j: --section START-END for yt-dlp video/audio fetch."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.cli import fetch_source_audio, fetch_source_video
from src.integrations.asset_fetch import sections, yt_dlp_audio, yt_dlp_video
from src.pipeline import source_fetch_run as sfr


@pytest.mark.parametrize(
    "text, expected",
    [("90-150", (90.0, 150.0)), ("1:30-2:45.5", (90.0, 165.5)), ("01:02:03-1:02:10", (3723.0, 3730.0))],
)
def test_parse_section(text, expected):
    assert sections.parse_section(text) == expected


@pytest.mark.parametrize("text", ["90", "150-90", "1:xx-2:00", "10-10"])
def test_parse_section_rejects(text):
    with pytest.raises(sections.SectionError):
        sections.parse_section(text)


def test_download_commands_carry_section():
    spec = sections.to_ytdlp_section(90, 150)
    assert spec == "*90.000-150.000"
    video = yt_dlp_video._download_command("yt", "https://e.test/v", "o.%(ext)s", "b", download_section=spec)
    audio = yt_dlp_audio._download_command("yt", "https://e.test/v", "o.%(ext)s", download_section=spec)
    for command in (video, audio):
        assert command[command.index("--download-sections") + 1] == spec
        assert command.index("--download-sections") < command.index("-o")
    assert "--download-sections" not in yt_dlp_audio._download_command("yt", "https://e.test/v", "o")


def _rights(tmp_path: Path) -> None:
    episode = tmp_path / "episodes" / "ep_sec"
    episode.mkdir(parents=True)
    (episode / "rights_manifest.json").write_text(json.dumps({"episode_id": "ep_sec"}), encoding="utf-8")


def test_cli_dry_run_reports_section_and_rejects_wrong_mode(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _rights(tmp_path)
    rc = fetch_source_video.run(
        ["--episode-id", "ep_sec", "--material-id", "v", "--mode", "yt-dlp-video",
         "--source-url", "https://example.test/v", "--section", "1:30-2:00", "--yt-dlp-path", "yt", "--dry-run"]
    )
    out = capsys.readouterr().out
    assert rc == 0
    assert "*90.000-120.000" in out
    # a section fetch asks for HLS first (YouTube stalls ffmpeg reading a DASH file)
    payload = json.loads(out[out.index("{"):out.rindex("}") + 1])
    assert payload["format_selector"] == yt_dlp_video.SECTION_FORMAT_SELECTOR
    assert payload["format_selector"].startswith("bv*[protocol^=m3u8]")
    assert payload["format_selector"].endswith(yt_dlp_video.DEFAULT_FORMAT_SELECTOR)
    assert fetch_source_audio.run(
        ["--episode-id", "ep_sec", "--material-id", "a", "--mode", "fake",
         "--source-url", "https://example.test/v", "--section", "0-10"]
    ) == 2
    assert fetch_source_video.run(
        ["--episode-id", "ep_sec", "--material-id", "v", "--mode", "yt-dlp-video",
         "--source-url", "https://example.test/v", "--section", "20-10", "--dry-run"]
    ) == 2


def test_run_source_fetch_passes_section_to_media_only():
    readiness = {"episode_id": "ep", "root": Path("episodes"), "source_url": "https://e.test/v"}
    options = sfr.FetchOptions(section="0:10-0:40")
    assert "--section" in sfr.build_cli_argv("video", readiness, options, dry_run=True)
    assert "--section" in sfr.build_cli_argv("audio", readiness, options, dry_run=True)
    assert "--section" not in sfr.build_cli_argv("subtitles", readiness, options, dry_run=True)
