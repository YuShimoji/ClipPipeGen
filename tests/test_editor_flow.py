import json

import pytest

from src.pipeline.edit_plan import propose_plan
from src.pipeline.editor_flow import _edited, latest_plan
from tests.test_edit_plan import cues, version


def test_lower_candidate_keeps_measured_ranking():
    subs = cues("扉が開いた", "えっ！", "いや、鍵が壊れた", "なるほど") + cues("誰か来た", "本当？", offset=20)
    plan = propose_plan(version(), subs, choose=2)
    assert [c["selected"] for c in plan["candidates"]] == [False, True]
    assert "首位" in plan["candidates"][0]["reason"]
    assert plan["segments"][0]["subtitle_ids"] == plan["candidates"][1]["subtitle_ids"][:1]
    with pytest.raises(ValueError):
        propose_plan(version(), subs, choose=3)


def test_plan_goes_stale_when_the_version_moves(tmp_path):
    subs = cues("扉が開いた", "えっ！", "いや、鍵が壊れた")
    plan = propose_plan(version(), subs)
    (tmp_path / "edit_plans").mkdir()
    (tmp_path / "edit_plans" / "p.json").write_text(json.dumps(plan), encoding="utf-8")
    (tmp_path / "edit_pack.json").write_text(json.dumps({"subtitles": subs}), encoding="utf-8")
    shown = latest_plan(tmp_path, tmp_path, {"current_version": version()})
    assert shown["state"] == "ready" and shown["segments"][0]["texts"] == ["扉が開いた"]
    moved = {**version(), "version_id": "sel_0002"}
    assert latest_plan(tmp_path, tmp_path, {"current_version": moved})["state"] == "stale"
    assert latest_plan(tmp_path, tmp_path, {"current_version": {**moved, "edit": {"plan": plan}}})["state"] == "applied"


def test_automatic_whole_range_is_not_an_edit(tmp_path, monkeypatch):
    doc = {"current_version": "b", "versions": [
        {"version_id": "a"}, {"version_id": "b", "parent": "a", "edit": {"op": "set_range", "before": None}}]}
    monkeypatch.setattr("src.pipeline.editor_flow.load_selection", lambda _: doc)
    assert not _edited(tmp_path)
    doc["versions"][1]["edit"]["before"] = [0, 60]
    assert _edited(tmp_path)
