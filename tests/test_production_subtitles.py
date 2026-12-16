from __future__ import annotations

import copy
import hashlib
from pathlib import Path

import pytest

from src.integrations.render import production_subtitles as ps


def _profile() -> dict:
    return ps.load_profile()


def _keifont_dirs() -> list[Path] | None:
    try:
        font = ps.resolve_font(_profile())
    except ps.ProductionSubtitleError:
        return None
    return [Path(font["directory"])]


KEIFONT_DIRS = _keifont_dirs()
needs_keifont = pytest.mark.skipif(KEIFONT_DIRS is None, reason="profile font not installed")


def test_default_profile_is_valid_and_hash_is_stable() -> None:
    profile = _profile()
    assert profile["feature_id"] == "ED-21"
    assert profile["text"]["emoji_policy"] in ps.EMOJI_POLICIES
    assert ps.profile_sha256(profile) == ps.profile_sha256(copy.deepcopy(profile))
    # 本人決定（2026-12-09「絵文字を消す」）: the production default is strip.
    assert profile["text"]["emoji_policy"] == "strip"
    assert profile["text"]["emoji_policy_decision"] == "user_decided_strip_2026-12-09"
    changed = ps.with_emoji_policy(profile, "keep_monochrome")
    assert changed["text"]["emoji_policy"] == "keep_monochrome"
    assert profile["text"]["emoji_policy"] == "strip"
    assert ps.profile_sha256(changed) != ps.profile_sha256(profile)


def test_profile_validation_rejects_bad_values() -> None:
    profile = _profile()
    broken = copy.deepcopy(profile)
    broken["layout"]["presentation_mode"] = "top_left"
    with pytest.raises(ps.ProductionSubtitleError):
        ps.validate_profile(broken)
    with pytest.raises(ps.ProductionSubtitleError):
        ps.with_emoji_policy(profile, "colour")


def test_resolve_font_requires_matching_sha(tmp_path: Path) -> None:
    profile = copy.deepcopy(_profile())
    font_file = tmp_path / profile["font"]["file_name"]
    font_file.write_bytes(b"not the profiled font")
    with pytest.raises(ps.ProductionSubtitleError, match="sha256 differs"):
        ps.resolve_font(profile, search_dirs=[tmp_path])
    profile["font"]["sha256"] = hashlib.sha256(b"not the profiled font").hexdigest()
    resolved = ps.resolve_font(profile, search_dirs=[tmp_path / "missing", tmp_path])
    assert resolved["status"] == "resolved"
    assert resolved["directory"] == str(tmp_path)
    with pytest.raises(ps.ProductionSubtitleError, match="not installed"):
        ps.resolve_font(profile, search_dirs=[tmp_path / "missing"])


def test_font_search_dirs_put_explicit_dirs_first(tmp_path: Path) -> None:
    dirs = ps.font_search_dirs({ps.FONT_DIRS_ENV_VAR: str(tmp_path), "LOCALAPPDATA": "L"})
    assert dirs[0] == tmp_path
    assert Path("L") / "Microsoft" / "Windows" / "Fonts" in dirs


def test_whitespace_rules_remove_gaps_around_japanese_punctuation() -> None:
    assert ps.normalize_whitespace("そうですね、 はい 。") == "そうですね、はい。"
    assert ps.normalize_whitespace("「 召喚 」") == "「召喚」"
    assert ps.normalize_whitespace("Hello   world") == "Hello world"
    assert ps.join_authored_lines(["こんなゾクゾクするバトルは", "久しぶりだ…！"]) == (
        "こんなゾクゾクするバトルは久しぶりだ…！"
    )
    assert ps.join_authored_lines(["GG", "nice"]) == "GG nice"


def test_emoji_policy_strip_removes_only_unsupported_emoji() -> None:
    supported = {ord(char) for char in "いいね★"}
    keep = ps.normalize_cue_text("いいね👍️★", emoji_policy="keep_monochrome", supported_codepoints=supported)
    assert keep["text"] == "いいね👍️★"
    assert keep["unsupported_emoji_kept"] == ["U+1F44D", "U+FE0F"]
    assert keep["emoji_removed"] == []
    strip = ps.normalize_cue_text("いいね👍️★", emoji_policy="strip", supported_codepoints=supported)
    assert strip["text"] == "いいね★"
    assert strip["emoji_removed"] == ["U+1F44D", "U+FE0F"]
    assert strip["unsupported_emoji_kept"] == []


def test_unsupported_non_emoji_glyph_is_reported() -> None:
    readback = ps.normalize_cue_text("Ω", emoji_policy="strip", supported_codepoints=set())
    assert readback["unsupported_non_emoji"] == ["U+03A9"]


def test_layout_scales_with_frame_size() -> None:
    profile = _profile()
    full = ps.compute_layout(profile, frame_width=1920, frame_height=1080)
    assert full["font_size"] == round(1080 * profile["layout"]["font_size_to_frame_height"])
    assert full["anchor_x"] == 960
    assert full["anchor_y"] == 1080 - full["bottom_margin"]
    assert full["safe_width"] == 1920 - 2 * full["margin_left"]
    small = ps.compute_layout(profile, frame_width=160, frame_height=90)
    assert small["font_size"] >= profile["layout"]["minimum_font_size_pixels"]
    with pytest.raises(ps.ProductionSubtitleError):
        ps.compute_layout(profile, frame_width=0, frame_height=1080)


def test_ass_helpers_escape_and_format() -> None:
    assert ps._ass_colour("#112233", alpha=128) == "&H80332211"
    assert ps._ass_text("a{b}\\c") == "a\\{b\\}\\\\c"
    assert ps._ass_time(3723.456) == "1:02:03.46"


def test_font_readback_evaluation_allows_only_kept_emoji() -> None:
    subtitle = {"emoji_kept_codepoints": ["U+1F44D"]}
    selection = [{"requested_family": "Keifont", "resolved_family": "Keifont"}]
    ok = ps.evaluate_font_readback(
        {"selections": selection, "substitutions": [], "glyph_fallbacks": [{"codepoint": "U+1F44D"}]},
        subtitle_readback=subtitle,
    )
    assert ok["status"] == "passed"
    bad = ps.evaluate_font_readback(
        {"selections": selection, "substitutions": [], "glyph_fallbacks": [{"codepoint": "U+03A9"}]},
        subtitle_readback=subtitle,
    )
    assert bad["status"] == "failed"
    unseen = ps.evaluate_font_readback({"selections": []}, subtitle_readback=subtitle)
    assert unseen["status"] == "failed"


@needs_keifont
def test_build_production_subtitles_keeps_authored_breaks_and_times(tmp_path: Path) -> None:
    cues = [
        {"cue_id": "c1", "start_seconds": 0.0, "end_seconds": 3.0, "text": "こんなゾクゾクするバトルは\n久しぶりだ…！"},
        {"cue_id": "c2", "start_seconds": 2.0, "end_seconds": 4.0, "text": "いいね👍"},
        {"cue_id": "c3", "start_seconds": 4.0, "end_seconds": 4.05, "text": "😄"},
    ]
    keep_ass = tmp_path / "keep.ass"
    keep = ps.build_production_subtitles(
        cues,
        frame_width=1920,
        frame_height=1080,
        ass_path=keep_ass,
        profile=ps.with_emoji_policy(_profile(), "keep_monochrome"),
        font_dirs=KEIFONT_DIRS,
    )
    assert keep["status"] == "passed"
    first = keep["items"][0]
    assert first["wrapped_lines"] == ["こんなゾクゾクするバトルは", "久しぶりだ…！"]
    assert first["selected_break_reason"] == "authored_line_breaks_fit_safe_width"
    assert first["end_seconds"] == 2.0 and first["replaced_by_next_cue"] is True
    assert keep["items"][2]["end_seconds"] == pytest.approx(4.2)
    assert keep["emoji_kept_codepoints"] == ["U+1F44D", "U+1F604"]
    ass_text = keep_ass.read_bytes().decode("utf-8")
    assert "\r" not in ass_text
    assert "こんなゾクゾクするバトルは\\N久しぶりだ…！" in ass_text
    assert f"Style: {ps.ASS_STYLE_NAME},Keifont,100," in ass_text

    cues[1].update(end_seconds=2.05, cut_end_seconds=2.1)
    strip = ps.build_production_subtitles(
        cues,
        frame_width=1920,
        frame_height=1080,
        ass_path=tmp_path / "strip.ass",
        font_dirs=KEIFONT_DIRS,
    )
    assert strip["status"] == "passed"
    assert strip["items"][1]["end_seconds"] == 2.1
    assert [item["text"] for item in strip["items"]] == ["こんなゾクゾクするバトルは久しぶりだ…！", "いいね"]
    assert strip["dropped"][0]["cue_id"] == "c3"
    assert strip["emoji_removed_cue_count"] == 1


@needs_keifont
def test_build_production_subtitles_flags_overlong_cue(tmp_path: Path) -> None:
    text = "あいうえおかきくけこさしすせそたちつてとなにぬねのはひふへほまみむめもやゆよらりるれろわをん" * 2
    readback = ps.build_production_subtitles(
        [{"cue_id": "long", "start_seconds": 0.0, "end_seconds": 2.0, "text": text}],
        frame_width=1920,
        frame_height=1080,
        ass_path=tmp_path / "long.ass",
        font_dirs=KEIFONT_DIRS,
    )
    assert readback["status"] == "failed"
    assert readback["violations"][0]["kind"] == "too_many_lines"
