"""trace-clip-source: clip description -> original stream link, timestamp and section."""

from __future__ import annotations

import json
from pathlib import Path

from src.cli import trace_clip_source as tc

DESC = """銃ししろんの強さに驚くスバルおかゆ
元配信
スバル: https://www.youtube.com/live/AAAAAAAAAAA?si=x&t=5541
おかゆ: https://youtu.be/BBBBBBBBBBB?t=1h32m40s
ぼたん https://www.youtube.com/watch?v=CCCCCCCCCCC
この動画 https://youtu.be/CLIPCLIPCLI
"""


def test_candidates_put_timestamped_links_first_and_skip_the_clip_itself() -> None:
    found = tc.candidates({"id": "CLIPCLIPCLI", "description": DESC})
    assert [c["video_id"] for c in found] == ["AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC"]
    assert found[0]["times"] == [5541.0] and found[1]["times"] == [5560.0] and found[2]["times"] == []
    assert "スバル" in found[0]["context"]


def test_section_pads_before_the_moment_and_covers_the_clip() -> None:
    assert tc.propose_section(5541, 95) == "1:31:21-1:34:56"
    assert tc.propose_section(30, None) == "0:00:00-0:03:30"
    assert tc.propose_section(100, 2000) == "0:00:40-0:11:40"  # capped at 10 minutes after the moment


def test_cli_reads_saved_metadata(tmp_path: Path, capsys) -> None:
    info = tmp_path / "clip.json"
    info.write_text(json.dumps({"id": "CLIPCLIPCLI", "title": "t", "duration": 95, "description": DESC}, ensure_ascii=False), encoding="utf-8")
    assert tc.run(["--info-json", str(info)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["candidates"][0]["sections"] == ["1:31:21-1:34:56"]


def test_no_link_is_reported_not_guessed(tmp_path: Path, capsys) -> None:
    info = tmp_path / "clip.json"
    info.write_text(json.dumps({"id": "X" * 11, "description": "no links here"}), encoding="utf-8")
    assert tc.run(["--info-json", str(info)]) == 1
    assert "note" in json.loads(capsys.readouterr().out)
