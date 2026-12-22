"""Development unit 3a: use-id intervals, source <-> output mapping, boundary-aware subtitles."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from src.pipeline import use_timeline as ut
from src.pipeline.episode_selection import (
    SelectionError,
    build_selection_status,
    build_use_timeline_status,
    reselect_version,
    revise_uses,
    summarize_use_timeline,
)
from tests.test_episode_selection import EP, _adopt, _register, _render, base  # noqa: F401  (fixture)


def _version(uses, excluded=None):
    return {"uses": uses, "excluded": excluded or []}


def test_timeline_maps_both_directions_and_reuse_hits_every_use() -> None:
    uses = [
        {"use_id": "use_001", "source_range": [10.0, 20.0]},
        {"use_id": "use_002", "source_range": [30.0, 35.0]},
        {"use_id": "use_003", "source_range": [12.0, 14.0]},  # a later repeat is its own use id
    ]
    tl = ut.build_timeline(uses)
    assert tl["output_duration"] == 17.0
    assert [r["output_start"] for r in tl["uses"]] == [0.0, 10.0, 15.0]
    assert ut.output_to_source(tl, 11.5) == {"use_id": "use_002", "source_time": 31.5}
    assert ut.output_to_source(tl, 17.0) is None  # half-open: the end is past the last frame
    assert ut.source_to_output(tl, 13.0) == [{"use_id": "use_001", "output_time": 3.0}, {"use_id": "use_003", "output_time": 16.0}]
    assert ut.source_to_output(tl, 25.0) == []  # unused source time


def test_whole_range_use_must_get_an_explicit_range_first() -> None:
    with pytest.raises(ut.TimelineError) as err:
        ut.build_timeline([{"use_id": "use_001", "source_range": None}])
    assert err.value.code == "range_unknown"


def test_cut_gap_then_restore_returns_the_same_uses() -> None:
    start = _version([{"use_id": "use_001", "roles": ["video", "audio"], "source_range": [0.0, 60.0]}])
    uses, excluded, change = ut.apply_edit(start, {"op": "cut_gap", "use_id": "use_001", "start": 20.0, "end": 28.5})
    assert [u["source_range"] for u in uses] == [[0.0, 20.0], [28.5, 60.0]]
    assert change["new_use_id"] == "use_002" and excluded[0]["between"] == ["use_001", "use_002"]
    assert ut.build_timeline(uses)["output_duration"] == 51.5

    uses2, excluded2, _ = ut.apply_edit(_version(uses, excluded), {"op": "restore_gap", "gap_id": "gap_001"})
    assert uses2 == [{"use_id": "use_001", "roles": ["video", "audio"], "source_range": [0.0, 60.0]}]
    assert excluded2 == []


def test_restore_refuses_when_the_neighbours_were_trimmed_and_ranges_cannot_swallow_a_gap() -> None:
    v = _version([{"use_id": "use_001", "source_range": [0.0, 60.0]}])
    uses, excluded, _ = ut.apply_edit(v, {"op": "cut_gap", "use_id": "use_001", "start": 20.0, "end": 30.0})
    trimmed, excluded, _ = ut.apply_edit(_version(uses, excluded), {"op": "set_range", "use_id": "use_001", "start": 0.0, "end": 18.0})
    with pytest.raises(ut.TimelineError) as err:
        ut.apply_edit(_version(trimmed, excluded), {"op": "restore_gap", "gap_id": "gap_001"})
    assert err.value.code == "not_adjacent"
    with pytest.raises(ut.TimelineError) as err:
        ut.apply_edit(_version(trimmed, excluded), {"op": "set_range", "use_id": "use_001", "start": 0.0, "end": 25.0})
    assert err.value.code == "overlaps_gap"
    with pytest.raises(ut.TimelineError) as err:
        ut.apply_edit(_version(trimmed, excluded), {"op": "cut_gap", "use_id": "use_002", "start": 30.0, "end": 31.0})
    assert err.value.code == "gap_not_interior"


def test_new_use_ids_are_never_reissued() -> None:
    v = {"uses": [{"use_id": "use_001", "source_range": [0.0, 60.0]}], "excluded": [], "issued_use_ids": ["use_001", "use_002"], "issued_gap_ids": ["gap_001"]}
    _, excluded, change = ut.apply_edit(v, {"op": "cut_gap", "use_id": "use_001", "start": 10.0, "end": 12.0})
    assert change["new_use_id"] == "use_003" and excluded[0]["gap_id"] == "gap_002"


def test_subtitles_crossing_a_cut_are_shown_on_both_sides_and_excluded_text_is_reported() -> None:
    uses = [{"use_id": "use_001", "source_range": [0.0, 20.0]}, {"use_id": "use_002", "source_range": [28.0, 40.0]}]
    excluded = [{"gap_id": "gap_001", "source_range": [20.0, 28.0], "between": ["use_001", "use_002"]}]
    subs = [
        {"id": "s1", "start_seconds": 2.0, "end_seconds": 4.0, "text": "whole"},
        {"id": "s2", "start_seconds": 19.0, "end_seconds": 21.0, "text": "head of the gap"},
        {"id": "s3", "start_seconds": 22.0, "end_seconds": 25.0, "text": "inside the gap"},
        {"id": "s4", "start_seconds": 27.5, "end_seconds": 29.0, "text": "tail of the gap"},
        {"id": "s5", "start_seconds": 45.0, "end_seconds": 46.0, "text": "after the last use"},
    ]
    tl = ut.build_timeline(uses)
    m = ut.map_subtitles(tl, subs, excluded)
    states = {c["subtitle_id"]: c["state"] for c in m["cues"]}
    assert states == {"s1": "whole", "s2": "partially_excluded", "s3": "excluded", "s4": "partially_excluded", "s5": "outside_uses"}
    s2 = next(c for c in m["cues"] if c["subtitle_id"] == "s2")["segments"]
    assert [(x["output_start"], x["output_end"]) for x in s2] == [(19.0, 20.0)]
    s4 = next(c for c in m["cues"] if c["subtitle_id"] == "s4")["segments"]
    assert [(x["use_id"], x["output_start"], x["output_end"]) for x in s4] == [("use_002", 20.0, 21.0)]
    assert m["checks"]["output_overlap_count"] == 0 and m["checks"]["zero_length_count"] == 0
    assert m["boundary_listen"] == [{"after_use_id": "use_001", "output_time": 20.0, "subtitle_ids": ["s2", "s4"]}]


def test_cue_spanning_two_adjacent_uses_is_split_not_dropped() -> None:
    uses = [{"use_id": "use_001", "source_range": [0.0, 10.0]}, {"use_id": "use_002", "source_range": [10.0, 20.0]}]
    m = ut.map_subtitles(ut.build_timeline(uses), [{"id": "s1", "start_seconds": 9.0, "end_seconds": 11.0, "text": "x"}])
    cue = m["cues"][0]
    assert cue["state"] == "split_across_uses"
    assert [(x["use_id"], x["output_start"], x["output_end"]) for x in cue["segments"]] == [("use_001", 9.0, 10.0), ("use_002", 10.0, 11.0)]


# ---------- episode selection integration ----------


def _edit(base: Path, **edit):
    reason = edit.pop("reason", "")
    dry = edit.pop("dry_run", False)
    return revise_uses(episode_dir=EP, base_dir=base, edit=edit, edited_by="user:test", reason=reason, dry_run=dry)


def test_editing_uses_moves_the_current_output_to_history_and_reselect_brings_it_back(base: Path) -> None:  # noqa: F811
    _adopt(base, "vid_a", "aud_a")
    with pytest.raises(SelectionError) as err:
        _edit(base, op="cut_gap", use_id="use_001", start=5.0, end=6.0)
    assert err.value.code == "range_unknown"

    _edit(base, op="set_range", use_id="use_001", start=0.0, end=30.0, reason="頭尾を決める")
    assert _render(base, "out_full")["state"] == "current"

    preview = _edit(base, op="cut_gap", use_id="use_001", start=10.0, end=14.0, reason="待ちを詰める", dry_run=True)
    assert preview["written"] is False
    assert preview["impact"]["current_output_leaves"]["output_id"] == "out_full"
    assert build_selection_status(base / EP, base)["current_output"]["output_id"] == "out_full"

    cut = _edit(base, op="cut_gap", use_id="use_001", start=10.0, end=14.0, reason="待ちを詰める")
    assert cut["version"]["origin"] == "edit" and cut["version"]["parent"] == "sel_0002"
    assert cut["timeline"]["output_duration"] == 26.0
    status = build_selection_status(base / EP, base)
    assert status["current_output"] is None
    assert [o["output_id"] for o in status["history"]["outputs"]] == ["out_full"]

    # Restoring the gap gives back the same input, so the earlier output is current again.
    _edit(base, op="restore_gap", gap_id="gap_001", reason="戻す")
    assert build_selection_status(base / EP, base)["current_output"]["output_id"] == "out_full"

    # Cut again: the right-hand part gets a fresh id, not the restored use_002.
    again = _edit(base, op="cut_gap", use_id="use_001", start=10.0, end=12.0)
    assert again["version"]["edit"]["new_use_id"] == "use_003"
    assert again["version"]["edit"]["gap_id"] == "gap_002"

    # Branching from the version with the first cut restores its uses and gap.
    back = reselect_version(episode_dir=EP, base_dir=base, version_id=cut["version"]["version_id"], selected_by="user:test")
    assert [u["use_id"] for u in back["version"]["uses"]] == ["use_001", "use_002"]
    assert back["version"]["excluded"][0]["gap_id"] == "gap_001"


def test_use_timeline_status_maps_edit_pack_subtitles(base: Path) -> None:  # noqa: F811
    assert build_use_timeline_status(base / EP, base)["state"] == "unreconciled"
    _adopt(base, "vid_a", "aud_a")
    assert build_use_timeline_status(base / EP, base)["state"] == "range_unknown"
    _edit(base, op="set_range", use_id="use_001", start=0.0, end=30.0)
    _edit(base, op="cut_gap", use_id="use_001", start=10.0, end=14.0)
    pack = {"cut_candidates": [], "subtitles": [{"id": "s1", "start_seconds": 9.5, "end_seconds": 15.0, "text": "またぐ"}]}
    (base / EP / "edit_pack.json").write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    status = build_use_timeline_status(base / EP, base)
    cue = status["subtitles"]["cues"][0]
    assert cue["state"] == "partially_excluded" and cue["gaps"] == ["gap_001"]
    assert [(s["use_id"], s["output_start"], s["output_end"]) for s in cue["segments"]] == [("use_001", 9.5, 10.0), ("use_002", 10.0, 11.0)]

    # the compact form status-episode carries for the GUI Episode tab
    summary = summarize_use_timeline(base / EP, base)
    assert summary["state"] == "ok" and summary["output_duration"] == 26.0
    assert [(u["use_id"], u["output_start"], u["output_end"]) for u in summary["uses"]] == [("use_001", 0.0, 10.0), ("use_002", 10.0, 26.0)]
    assert [g["gap_id"] for g in summary["excluded"]] == ["gap_001"]
    assert summary["subtitles"]["state_counts"] == {"partially_excluded": 1}
    assert summary["subtitles"]["partially_excluded"] == [{"subtitle_id": "s1", "source_range": [9.5, 15.0], "gaps": ["gap_001"]}]
    assert "cues" not in summary["subtitles"]


def test_use_timeline_summary_reports_missing_adoption(base: Path) -> None:  # noqa: F811
    assert summarize_use_timeline(base / EP, base)["state"] == "unreconciled"


def test_adopting_new_media_marks_explicit_uses_and_gaps_for_recheck(base: Path) -> None:  # noqa: F811
    _adopt(base, "vid_a", "aud_a")
    _edit(base, op="set_range", use_id="use_001", start=0.0, end=30.0)
    _edit(base, op="cut_gap", use_id="use_001", start=10.0, end=14.0)
    _register(base, "vid_b", "source_video", b"video-B")
    result = _adopt(base, "vid_b", "aud_a")
    assert result["impact"]["uses_to_recheck"] == ["use_001", "use_002"]
    assert result["version"]["excluded"][0]["recheck"] == "media_changed"


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
def test_render_uses_concatenates_ranges_and_writes_mapped_srt(tmp_path: Path) -> None:
    from src.integrations.render import use_timeline_render

    video, audio = tmp_path / "v.mp4", tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=4", "-pix_fmt", "yuv420p", str(video)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=4", "-ar", "48000", str(audio)], check=True)
    uses = [{"use_id": "use_001", "source_range": [0.0, 1.0]}, {"use_id": "use_002", "source_range": [2.0, 3.0]}]
    tl = ut.build_timeline(uses)
    mapped = ut.map_subtitles(tl, [{"id": "s1", "start_seconds": 0.5, "end_seconds": 2.5, "text": "またぐ"}])
    media = {"video": {"material_id": "v", "sha256": "x"}, "audio": {"material_id": "a", "sha256": "y"}}
    out = tmp_path / "render"
    out.mkdir()
    code = use_timeline_render.render_uses(video_path=video, audio_path=audio, media=media, uses=uses, timeline=tl, subtitles=mapped, render_dir=out)
    receipt = json.loads((out / "render_receipt.json").read_text(encoding="utf-8"))
    assert code == 0 and receipt["status"] == "succeeded", receipt["problems"]
    assert abs(receipt["probe"]["duration"] - 2.0) <= use_timeline_render.DURATION_TOLERANCE_SEC
    srt = (out / "subtitles.srt").read_text(encoding="utf-8")
    assert "00:00:00,500 --> 00:00:01,000" in srt and "00:00:01,000 --> 00:00:01,500" in srt


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
def test_replay_from_saved_recipe_reproduces_and_refuses_changed_inputs(tmp_path: Path) -> None:
    from src.integrations.render import use_timeline_render as r

    video, audio = tmp_path / "v.mp4", tmp_path / "a.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=4", "-pix_fmt", "yuv420p", str(video)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=4", "-ar", "48000", str(audio)], check=True)
    media = {
        "video": {"material_id": "v", "sha256": r._sha256(video), "path": "v.mp4"},
        "audio": {"material_id": "a", "sha256": r._sha256(audio), "path": "a.wav"},
    }
    uses = [{"use_id": "use_001", "source_range": [0.0, 1.0]}, {"use_id": "use_002", "source_range": [2.0, 3.5]}]
    tl = ut.build_timeline(uses)
    first = tmp_path / "renders" / "out_1"
    first.mkdir(parents=True)
    mapped = ut.map_subtitles(tl, [{"id": "s1", "start_seconds": 0.5, "end_seconds": 2.5, "text": "x"}])
    assert r.render_uses(video_path=video, audio_path=audio, media=media, uses=uses, timeline=tl, subtitles=mapped, render_dir=first) == 0
    receipt = json.loads((first / "render_receipt.json").read_text(encoding="utf-8"))
    assert receipt["environment"]["ffmpeg"] and len(receipt["frame_signatures"]) == len(r.sample_times(tl))

    again = r.replay(first / "recipe.json", base=tmp_path, out_dir=tmp_path / "replays" / "a", original_receipt=receipt)
    assert again["verdict"] in ("identical_bytes", "same_picture"), again
    assert again["srt_same"] and again["frames"]["same_picture"]

    recipe = json.loads((first / "recipe.json").read_text(encoding="utf-8"))
    recipe["uses"][1]["source_range"] = [2.0, 3.0]  # a silent change to the editor's decision
    (first / "recipe.json").write_text(json.dumps(recipe), encoding="utf-8")
    assert r.replay(first / "recipe.json", base=tmp_path, out_dir=tmp_path / "replays" / "b")["verdict"] == "cannot_replay"
    recipe["uses"][1]["source_range"] = [2.0, 3.5]
    (first / "recipe.json").write_text(json.dumps(recipe), encoding="utf-8")

    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=30:duration=4", "-pix_fmt", "yuv420p", str(video)], check=True)
    changed = r.replay(first / "recipe.json", base=tmp_path, out_dir=tmp_path / "replays" / "c")
    assert changed["verdict"] == "cannot_replay" and "different bytes" in changed["reason"]


def test_signature_compare_flags_a_different_picture() -> None:
    from src.integrations.render import use_timeline_render as r

    a = [{"time": 1.0, "gray_hex": (bytes([10]) * 16).hex()}]
    b = [{"time": 1.0, "gray_hex": (bytes([60]) * 16).hex()}]
    assert r.compare_signatures(a, a)["same_picture"] is True
    assert r.compare_signatures(a, b)["same_picture"] is False


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
def test_selected_output_cli_checks_burned_subtitle_fonts(tmp_path: Path, monkeypatch, capsys) -> None:
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    from src.cli.main import main
    from src.integrations.render import use_timeline_render as r

    video, audio = tmp_path / "video.mp4", tmp_path / "audio.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=320x180:d=3", str(video)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=duration=3", str(audio)], check=True)
    _register(tmp_path, "vid", "source_video", video.read_bytes())
    _register(tmp_path, "aud", "source_audio", audio.read_bytes())
    pack = tmp_path / EP / "edit_pack.json"
    pack.write_text(json.dumps({"subtitles": [{"id": "s1", "start_seconds": 0, "end_seconds": 3, "text": "AAA"}]}), encoding="utf-8")
    _adopt(tmp_path, "vid", "aud")
    _edit(tmp_path, op="set_range", use_id="use_001", start=0, end=3)
    _edit(tmp_path, op="cut_gap", use_id="use_001", start=1, end=2)

    # Generate original fixture fonts. FFmpeg loads them per invocation.
    fonts_dir = tmp_path / "fonts"
    fonts_dir.mkdir()
    for family, width in (("CPGFixtureA", 550), ("CPGFixtureB", 300)):
        pen = TTGlyphPen(None)
        pen.moveTo((50, 0))
        pen.lineTo((width, 0))
        pen.lineTo((width, 700))
        pen.closePath()
        font = FontBuilder(1000, isTTF=True)
        font.setupGlyphOrder([".notdef", "A"])
        font.setupCharacterMap({65: "A"})
        font.setupGlyf({".notdef": TTGlyphPen(None).glyph(), "A": pen.glyph()})
        font.setupHorizontalMetrics({".notdef": (600, 0), "A": (600, 50)})
        font.setupHorizontalHeader(ascent=800, descent=-200)
        font.setupNameTable({"familyName": family, "styleName": "Regular", "psName": family})
        font.setupOS2(sTypoAscender=800, sTypoDescender=-200, usWinAscent=800, usWinDescent=200)
        font.setupPost()
        font.save(fonts_dir / f"{family}.ttf")

    family = "CPGFixtureA"
    build_filters = r.build_filters
    escaped = fonts_dir.as_posix().replace(":", r"\:")

    def fixture_filters(*args, **kwargs):
        filters = build_filters(*args, **kwargs)
        if kwargs["srt_path"] is None:
            return filters
        return filters.replace(
            ",format=yuv420p[vout]", f":fontsdir='{escaped}':force_style='FontName={family}',format=yuv420p[vout]"
        )

    monkeypatch.setattr(r, "build_filters", fixture_filters)
    common = ["--episode-dir", EP, "--base-dir", str(tmp_path)]
    render = ["render-selected-output", *common, "--mode", "uses", "--audio-from", "adopted", "--burn-in-subtitles", "srt"]
    bound = ["replay-selected-output", *common, "--output-id", "with_text"]
    assert main([*render, "--output-id", "with_text"]) == 0, capsys.readouterr()
    capsys.readouterr()
    recipe_path = tmp_path / EP / "renders" / "with_text" / "recipe.json"
    recipe = json.loads(recipe_path.read_text(encoding="utf-8"))
    assert [face["postscript_name"] for face in recipe["subtitle_fonts"]] == ["CPGFixtureA"]
    original = recipe_path.with_name("rendered_video.mp4").read_bytes()
    assert main(bound) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "identical_bytes"

    family = "CPGFixtureB"
    assert main(bound) == 1
    changed = json.loads(capsys.readouterr().out)
    assert changed["verdict"] == "cannot_replay" and "differs" in changed["reason"]
    assert [face["postscript_name"] for face in changed["observed_subtitle_fonts"]] == ["CPGFixtureB"]

    family = "CPGFixtureA"
    (fonts_dir / "CPGFixtureA.ttf").unlink()
    assert main(bound) == 1
    missing = json.loads(capsys.readouterr().out)
    assert missing["verdict"] == "cannot_replay" and "replaced" in missing["reason"]
    assert recipe_path.with_name("rendered_video.mp4").read_bytes() == original
    assert len(list((tmp_path / EP / "replays").glob("*/rendered_video.mp4"))) == 1

    recipe["subtitle_fonts"][0]["postscript_name"] = "Altered"
    recipe_path.write_text(json.dumps(recipe), encoding="utf-8")
    assert main(bound) == 1
    assert "recipe_sha256" in json.loads(capsys.readouterr().out)["reason"]

    recipe.pop("subtitle_fonts")
    recipe["recipe_sha256"] = r.recipe_sha256(
        media=recipe["media"], uses=recipe["uses"], segments=recipe["subtitle_segments"],
        burn_in=recipe["burn_in"], audio_from=recipe["audio_from"],
    )
    recipe_path.write_text(json.dumps(recipe), encoding="utf-8")
    assert main(bound) == 1
    legacy = json.loads(capsys.readouterr().out)
    assert legacy["verdict"] == "cannot_replay" and "no verified subtitle font identity" in legacy["reason"]

    pack.write_text("{}", encoding="utf-8")
    assert main([*render, "--output-id", "without_text"]) == 0, capsys.readouterr()
    capsys.readouterr()
    no_text = tmp_path / EP / "renders" / "without_text" / "recipe.json"
    assert "subtitle_fonts" not in json.loads(no_text.read_text(encoding="utf-8"))
    assert main(["replay-selected-output", *common, "--output-id", "without_text"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "identical_bytes"


def test_edit_cli_accepts_single_value_flags_used_by_the_gui(base: Path, capsys) -> None:  # noqa: F811
    from src.cli.episode_selection import run_edit_uses

    _adopt(base, "vid_a", "aud_a")
    common = ["--episode-dir", EP, "--base-dir", str(base), "--edited-by", "user:gui"]
    assert run_edit_uses(["--op", "set-range", "--use-id", "use_001", "--start", "0", "--end", "30", *common]) == 0
    assert run_edit_uses(["--op", "cut-gap", "--use-id", "use_001", "--start", "10", "--end", "12", *common]) == 0
    assert run_edit_uses(["--op", "restore-gap", "--gap-id", "gap_001", *common]) == 0
    capsys.readouterr()
    with pytest.raises(SystemExit):
        run_edit_uses(["--op", "cut-gap", "--use-id", "use_001", *common])


def _plan(version):
    return {
        "schema_version": "clippipegen.edit_plan.v1",
        "base_version_id": version["version_id"],
        "media_sha256": {k: v["sha256"] for k, v in version["media"].items()},
        "event": "test exchange", "made_by": "test", "rule_version": "1",
        "segments": [
            {"role": role, "source_range": [i, i + 0.5], "subtitle_ids": [str(i)], "reason": role}
            for i, role in enumerate(("setup", "reaction", "reply"))
        ],
        "excluded": [{"source_range": [0.5, 1], "reason": "aside", "subtitle_ids": []}],
        "missing_roles": ["afterglow"],
    }


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs FFmpeg")
def test_apply_plan_cli_and_reselect(tmp_path: Path, capsys):
    from src.cli.episode_selection import run_edit_uses

    for role, source, name in (("video", "color=s=160x90:d=4", "v.mp4"), ("audio", "sine=d=3", "a.wav")):
        path = tmp_path / name
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, str(path)], check=True)
        _register(tmp_path, role, "source_" + role, path.read_bytes())
    original = _adopt(tmp_path, "video", "audio")["version"]
    selection = tmp_path / EP / "episode_selection.json"
    before = selection.read_bytes()
    plan = _plan(original)
    path = tmp_path / EP / "edit_plans" / "test.json"
    path.parent.mkdir()
    args = ["--episode-dir", EP, "--base-dir", str(tmp_path), "--edited-by", "test",
            "--apply-plan", str(path.relative_to(tmp_path))]
    plan["segments"][-1]["source_range"][1] = 3.5  # fits the video but exceeds audio
    path.write_text(json.dumps(plan), encoding="utf-8")
    assert run_edit_uses(args) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "bad_range"
    path.write_text(json.dumps(_plan(original)), encoding="utf-8")
    assert run_edit_uses([*args, "--dry-run"]) == 0
    preview = json.loads(capsys.readouterr().out)
    assert not preview["written"] and selection.read_bytes() == before
    assert run_edit_uses(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["timeline"] == preview["timeline"]
    assert result["timeline"]["output_duration"] == 1.5
    first, applied = json.loads(selection.read_bytes())["versions"]
    assert first == original and applied["parent"] == first["version_id"]
    assert applied["excluded"][0]["reason"] == "aside"
    assert len(applied["uses"]) == 3
    opts = dict(episode_dir=EP, base_dir=tmp_path, selected_by="test")
    back = reselect_version(**opts, version_id=first["version_id"])["version"]
    assert back["uses"] == original["uses"] and not back["excluded"]
    again = reselect_version(**opts, version_id=applied["version_id"])["version"]
    assert again["uses"] == applied["uses"] and again["uses"][1]["split_from"] == again["uses"][0]["use_id"]
    reverse = again
    for gap in reversed(again["excluded"]):
        uses, gaps, _ = ut.apply_edit(reverse, {"op": "restore_gap", "gap_id": gap["gap_id"]})
        reverse = {"uses": uses, "excluded": gaps}
    assert not gaps and [u["source_range"] for u in uses] == [[0, 2.5]]
    for gap in again["excluded"]:
        restored = _edit(tmp_path, op="restore_gap", gap_id=gap["gap_id"])["version"]
    assert not restored["excluded"] and [u["source_range"] for u in restored["uses"]] == [[0, 2.5]]
    new = _edit(tmp_path, op="cut_gap", use_id=restored["uses"][0]["use_id"], start=1, end=2)["version"]
    assert new["uses"][1]["use_id"] == "use_005" and new["excluded"][0]["gap_id"] == "gap_003"


def test_invalid_plan_never_changes_selection(base: Path):
    _adopt(base, "vid_a", "aud_a")
    parent = _edit(base, op="set_range", use_id="use_001", start=0, end=3)["version"]
    selection = base / EP / "episode_selection.json"
    before = selection.read_bytes()

    def rejected(plan, code):
        with pytest.raises(SelectionError) as exc:
            revise_uses(episode_dir=EP, base_dir=base, edited_by="test", probe_duration=lambda _: 10,
                        edit={"op": "apply_plan", "plan": plan})
        assert exc.value.code == code
        assert selection.read_bytes() == before

    for pair in ([2, 4], [1.4, 2.5], [0, 0.25], [2.5, 2], [2, 2], [2, float("nan")], [-1, 0]):
        plan = _plan(parent)
        plan["segments"][-1]["source_range"] = pair
        rejected(plan, "bad_range")
    rejected({**_plan(parent), "base_version_id": "sel_0001"}, "stale_plan")
    rejected({**_plan(parent), "schema_version": "other"}, "schema")
    for role in ("video", "audio"):
        plan = _plan(parent)
        plan["media_sha256"][role] = "0" * 64
        rejected(plan, "media_changed")
    media = base / parent["media"]["audio"]["path"]
    media.write_bytes(b"x" * media.stat().st_size)
    rejected(_plan(parent), "media_changed")


def test_plan_does_not_overwrite_edit_during_probe(base: Path):
    plan = _plan(_adopt(base, "vid_a", "aud_a")["version"])
    selection = base / EP / "episode_selection.json"
    saved = []

    def probe(_):
        if not saved:
            _edit(base, op="set_range", use_id="use_001", start=0, end=3)
            saved.append(selection.read_bytes())
        return 10

    with pytest.raises(SelectionError) as exc:
        revise_uses(episode_dir=EP, base_dir=base, edited_by="test", probe_duration=probe,
                    edit={"op": "apply_plan", "plan": plan})
    assert exc.value.code == "stale_plan" and selection.read_bytes() == saved[0]
