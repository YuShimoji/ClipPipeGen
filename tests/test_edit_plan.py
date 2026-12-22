import json

from src.pipeline.edit_plan import ROLES, propose_plan, write_plan
from src.pipeline.use_timeline import apply_edit


def version():
    return {"version_id": "sel_0001", "media": {r: {"sha256": h * 64, "path": r} for r, h in (("video", "a"), ("audio", "b"))},
            "uses": [{"use_id": "use_001", "source_range": [0, 100]}]}


def cues(*lines, offset=0):
    return [{"id": f"s{i+offset}", "start_seconds": offset + i * 2, "end_seconds": offset + i * 2 + 1,
             "text": text} for i, text in enumerate(lines)]


def test_one_exchange_and_reversible_omission():
    subs = cues("扉が開いた", "えっ！", "えっと", "いや、鍵が壊れた", "なるほど")
    subs += cues("誰か来た", "本当？", offset=20)
    plan = propose_plan(version(), subs)
    assert [s["role"] for s in plan["segments"]] == list(ROLES)
    assert plan["missing_roles"] == []
    assert "不確か" in plan["segments"][2]["reason"]
    assert [c["rank"] for c in plan["candidates"]] == [1, 2]
    assert not plan["candidates"][1]["selected"] and plan["candidates"][1]["reason"]
    assert plan["excluded"][0]["subtitle_ids"] == ["s2"]
    assert all(s["reason"] and s["subtitle_ids"] for s in plan["segments"] + plan["excluded"])
    uses, gaps, _ = apply_edit(version(), {"op": "apply_plan", "plan": plan, "duration": 100})
    assert len(uses) == 4 and len(gaps) == 1 and gaps[0]["reason"]
    assert uses[0]["source_range"] == [0, 2]  # keep the pause


def test_missing_role_not_borrowed_across_islands_or_uses():
    subs = cues("雨だ", "えっ！") + cues("そうだ", "なるほど", offset=10)
    assert propose_plan(version(), subs)["missing_roles"] == ["reply", "afterglow"]
    v = version()
    v["uses"] = [{"source_range": [0, 1]}, {"source_range": [2, 20]}]
    plan = propose_plan(v, subs)
    assert not plan["segments"] and plan["insufficient_evidence"]
    assert plan["missing_roles"] == list(ROLES)


def test_overlap_and_no_reaction_leave_empty_proposal():
    subs = cues("雨だ", "えっ！")
    subs[0]["end_seconds"] = 3
    for rows in (subs, [], cues("空", "雲")):
        assert propose_plan(version(), rows)["insufficient_evidence"]


def test_append_only_and_selected_bounds(tmp_path, monkeypatch):
    v = version()
    v["uses"][0]["source_range"] = [2, 6]
    monkeypatch.setattr("src.pipeline.edit_plan.load_selection",
                        lambda _: {"versions": [v], "current_version": v["version_id"]})
    pack = {"episode_id": tmp_path.name, "subtitles": cues("前", "雨だ", "えっ！", "そうだ")}
    (tmp_path / "edit_pack.json").write_text(json.dumps(pack), encoding="utf-8")
    first, plan = write_plan(tmp_path, base_dir=tmp_path, probe_duration=lambda _: 100)
    second, _ = write_plan(tmp_path, base_dir=tmp_path, probe_duration=lambda _: 100)
    assert first != second and second.exists() and json.loads(first.read_text("utf-8")) == plan
    assert plan["segments"][0]["source_range"][0] == 2 and not plan["excluded"]

def test_rounded_subtitle_tail_uses_shorter_media_duration():
    subs = cues("雨だ", "えっ！", "次の話")
    plan = propose_plan(version(), subs, duration=4.9997)
    assert plan["excluded"][-1]["source_range"] == [3, 4.9997]
    apply_edit(version(), {"op": "apply_plan", "plan": plan, "duration": 4.9997})
