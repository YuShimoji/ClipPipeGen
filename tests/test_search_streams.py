"""Offline stream search through the real CLI and a stub yt-dlp process."""
from datetime import datetime
import json
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from src.cli.main import main
from src.integrations.asset_fetch import stream_search as streams

VID = "abcdefghijk"
CHANNEL = "UC" + "x" * 22
ROW = dict(id=VID, title="ゲーム大会", channel="花子", channel_id=CHANNEL)
DETAIL = dict(ROW, live_status="was_live",
              release_timestamp=datetime.fromisoformat("2026-12-22T15:00:00+00:00").timestamp())


@pytest.fixture
def offline(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(streams, "discover_yt_dlp", lambda: ("stub", "test"))
    responses = []

    def run(args, **kwargs):
        assert args[0] == "stub"
        assert {"--ignore-config", "--simulate", "--skip-download", "--dump-single-json"} <= set(args)
        target, data = responses.pop(0)
        assert args[-1].startswith(target)
        assert ("--flat-playlist" in args) == (not target.startswith("https://www.youtube.com/watch"))
        return CompletedProcess(args, int(data is None), json.dumps(data), "offline" if data is None else "")

    monkeypatch.setattr(streams.subprocess, "run", run)
    return responses


def test_period_channel_dedup_detail_and_save(offline, capsys):
    offline.extend([("ytsearch10:花子", {"entries": [ROW]}),
                    (f"https://www.youtube.com/channel/{CHANNEL}/streams", {"entries": [ROW]}),
                    ("https://www.youtube.com/watch", DETAIL)])
    assert main(["search-streams", "--performer", "花子", "--start", "2026-12-23", "--end", "2026-12-23"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report == json.loads(Path(report["path"]).read_text(encoding="utf-8"))
    assert report["conditions"]["start"] == "2026-12-23"
    candidate, = report["candidates"]
    assert candidate["video_id"] == VID and candidate["datetime"] == "2026-12-23T00:00:00+09:00"
    assert candidate["url"].endswith(VID) and "期間内" in candidate["reason"]
    assert not offline and len(report["scopes"]) == 2


def test_topic_partial_and_exclusions(offline):
    rows = [DETAIL, dict(DETAIL, id="b" * 11, title="雑談"), dict(DETAIL, id="c" * 11, live_status="not_live")]
    offline.extend([("ytsearch10:花子 大会", {"entries": rows}), ("https://www.youtube.com/channel", None)])
    report = streams.search("花子", "大会")
    assert report["status"] == "partial" and len(report["candidates"]) == 1
    assert len(report["excluded"]) == 2 and "offline" in report["failures"][0]


def test_no_results_vs_failed(offline):
    offline.extend([("ytsearch", {"entries": []}), ("ytsearch", None),
                    ("ytsearch", {"entries": [ROW]}), ("https://www.youtube.com/channel", {"entries": []}),
                    ("https://www.youtube.com/watch", dict(DETAIL, release_timestamp=None))])
    empty = streams.search("花子", "大会")
    assert empty["status"] == "empty" and empty["scopes"][1]["status"] == "unsearched"
    assert streams.search("花子", "大会")["status"] == "failed"
    assert streams.search("花子", "大会")["status"] == "failed"


def test_invalid_conditions_never_query(offline):
    with pytest.raises(ValueError):
        streams.search("花子")
    with pytest.raises(ValueError):
        streams.search("花子", start="2026-12-23", end="2026-12-22")
