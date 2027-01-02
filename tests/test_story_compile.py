"""ED-23: story plan validation, timing and a tiny real render."""

import copy
import json
import shutil
import subprocess

import pytest

from src.integrations.render import story_compile as sc

PLAN = {
    "schema_version": sc.PLAN_SCHEMA, "topic": "T", "fps": 30, "fonts": {"caption": "Arial", "card": "Arial"},
    "speakers": {"a": "#8A4FC8"},
    "sources": {"s1": {"path": "s1.mp4", "url": "u1", "credit": "2026/01/01"}, "s2": {"path": "s2.mp4", "url": "u2", "credit": "2026/02/01"}},
    "items": [
        {"kind": "clip", "source": "s1", "start": 1.0, "end": 3.0, "zooms": [{"start": 2.0, "end": 3.0, "x": 0.9, "y": 0.1, "scale": 2}],
         "captions": [{"start": 1.0, "end": 2.0, "text": "one", "speaker": "a"}, {"start": 2.0, "end": 3.0, "text": "two", "speaker": "a", "emphasis": True}]},
        {"kind": "card", "text": "later", "seconds": 0.5},
        {"kind": "clip", "source": "s2", "start": 0.5, "end": 1.5, "captions": [{"start": 0.5, "end": 1.5, "text": "three", "speaker": "a"}]},
    ],
}


def test_captions_follow_their_range_onto_the_output_clock():
    sc.validate_plan(PLAN)
    assert sc.item_offsets(PLAN) == ([0.0, 2.0, 2.5], 3.5)
    ass = sc.build_ass(PLAN)
    assert "0:00:02.50,0:00:03.50,S_a,,0,0,0,,three" in ass
    assert "0:00:01.00,0:00:02.00,Emph" in ass
    assert [s["length"] for s in sc.segments(PLAN)] == [1.0, 1.0, 0.5, 1.0]


def test_card_sound_is_generated_only_when_asked():
    assert sc.card_audio(PLAN, 1.0).startswith("anullsrc")
    plan = dict(PLAN, card_sound=True)
    assert sc.card_audio(plan, 1.5).startswith("aevalsrc")
    with pytest.raises(sc.StoryPlanError):
        sc.validate_plan(dict(PLAN, card_sound="yes"))


def test_long_emphasis_shrinks_to_stay_inside_the_frame():
    assert sc.emphasis_scale("見えるか！") == 100
    assert sc.emphasis_scale("雑談といえばこのサムネイル！") * 148 * 14 / 100 <= 1760


@pytest.mark.parametrize("change", [
    lambda p: p["items"][0]["captions"][1].update(start=1.5),
    lambda p: p["items"][0]["captions"][1].update(end=3.5),
    lambda p: p["items"][0]["captions"][0].update(speaker="nobody"),
    lambda p: p["items"][0]["captions"][0].update(text="x" * 40),
    lambda p: p["items"][0]["zooms"][0].update(end=9),
    lambda p: p["items"][2].update(source="none"),
])
def test_a_broken_plan_is_refused(change):
    plan = copy.deepcopy(PLAN)
    change(plan)
    with pytest.raises(sc.StoryPlanError):
        sc.validate_plan(plan)


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_two_sources_and_a_card_render_to_the_planned_length(tmp_path):
    for name in ("s1", "s2"):
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4", "-f", "lavfi", "-i", "sine=d=4",
                        "-shortest", str(tmp_path / f"{name}.mp4")], check=True)
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps(dict(PLAN, card_sound=True)), encoding="utf-8")
    receipt = sc.render(plan, tmp_path / "out")
    assert receipt["problems"] == [] and receipt["counts"]["streams"] == 2 and receipt["card_sound"] is True
    with pytest.raises(FileExistsError):
        sc.render(plan, tmp_path / "out")
