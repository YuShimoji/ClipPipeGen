"""SH-13 characterization: pin selector / ASS writer output before reduction.

The digests below were taken from the code before the unreachable ED-10ae..bc
stage generators were removed. A reduction that changes any selected token,
the selector readback, or a byte of the ASS writer output fails here.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from pathlib import Path

import pytest

from src.integrations.render import subtitle_preset_selector as selector
from src.integrations.render import editorial_video_candidate as editorial
from src.integrations.render import subtitle_overlay_visual_proof as overlay

SELECTOR_GRID_SHA256 = "1dd6eb562537db69c7528d8f94c86213a398c327a5a864c59ea4791e467bbac4"
SELECTOR_READBACK_SHA256 = "cef71a1d120769fc53454a3a4919335e145d597cc3c2f0d97bde0e56904f1679"
ASS_BADGE_LEFT_SHA256 = "aebb19ddbf217d67acb149275388186c02cb96df095822ac53d2879b3bc57f58"
ASS_BOTTOM_CENTER_SHA256 = "95aaf1b9771da28d56415b68b4729100c83b5e0d745a6e5645be600e945b0b60"


def _canonical_sha(payload: object) -> str:
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _selector_grid() -> list[dict]:
    rows = []
    for speaker_id, role, emotion, intensity, utterance, readability in itertools.product(
        (None, "Bancho", "Marine", "  "),
        selector.VALID_SPEAKER_ROLES + ("bogus",),
        selector.VALID_EMOTIONS + ("bogus",),
        (None, 0, 1, 2, 3, 9, "x"),
        selector.VALID_UTTERANCE_ROLES,
        selector.VALID_READABILITY_PRIORITIES,
    ):
        intent = {
            "speaker_id": speaker_id,
            "speaker_role": role,
            "emotion": emotion,
            "intensity": intensity,
            "utterance_role": utterance,
            "readability_priority": readability,
        }
        rows.append(selector.select_subtitle_preset(intent))
    rows.append(selector.select_subtitle_preset(None))
    rows.append(selector.select_subtitle_preset({}))
    return rows


def test_select_subtitle_preset_grid_is_unchanged() -> None:
    assert _canonical_sha(_selector_grid()) == SELECTOR_GRID_SHA256


def test_selector_readback_is_unchanged() -> None:
    assert _canonical_sha(selector.build_subtitle_preset_selector_readback()) == (
        SELECTOR_READBACK_SHA256
    )


def _raw_items() -> list[dict]:
    texts = [
        "こんなゾクゾクするバトルは 久しぶりだ…！",
        "a{b}\\c いいね👍",
        "そうですね、 はい。",
    ]
    return [
        {
            "subtitle_id": f"s{index}",
            "cut_id": "cut_001",
            "status": "included",
            "render_start_seconds": index * 1.5,
            "render_end_seconds": index * 1.5 + 2.0,
            "text": text,
        }
        for index, text in enumerate(texts)
    ]


def _ass_sha(tmp_path: Path, name: str, layout: dict) -> str:
    items = overlay._presentation_items(_raw_items(), layout=layout)
    path = tmp_path / f"{name}.ass"
    overlay._write_ass(path, items, layout=layout, review_label=None)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_write_ass_badge_left_is_unchanged(tmp_path: Path) -> None:
    layout = overlay._subtitle_layout_contract(
        frame_width=1920,
        frame_height=1080,
        mode="badge_left_dialogue",
        dimension_source="golden",
    )
    assert _ass_sha(tmp_path, "badge", layout) == ASS_BADGE_LEFT_SHA256


def test_write_ass_out13_editorial_is_unchanged(tmp_path: Path) -> None:
    style = overlay._diagnostic_ass_style_for_candidate(overlay.ED10L_KEIFONT_CANDIDATE_ID)
    layout = editorial._editorial_subtitle_layout_contract(
        frame_width=1920,
        frame_height=1080,
        dimension_source="golden",
        diagnostic_ass_style=style,
    )
    assert _ass_sha(tmp_path, "editorial", layout) == ASS_BOTTOM_CENTER_SHA256


# --- overlay proof profiles kept by SH-13 -----------------------------------
# Every output file of build_subtitle_overlay_visual_proof (fake ffmpeg runner,
# fixed clock, temp root replaced by <ROOT>) for the profiles that stay in use.
# Taken before the historical ed10p/r/y/z profile branches were removed.

OVERLAY_ROOT_TOKEN = "ovgold_root"
OVERLAY_PROFILE_CASES = {
    "default": ({}, ["cut_002", "cut_003"], "OVERLAY_DEFAULT"),
    "ed10g_candidate": (
        {"typography_decoration_candidate_id": "noto_sans_jp_clean_outline"},
        ["cut_002", "cut_003"],
        "OVERLAY_ED10G",
    ),
    "ed10i_candidate": (
        {"typography_decoration_candidate_id": "ed10i_meiryo_bold_fill_outline_balance"},
        ["cut_002", "cut_003"],
        "OVERLAY_ED10I",
    ),
    "ed10j_candidate": (
        {"typography_decoration_candidate_id": "ed10j_biz_udgothic_bold_telop_candidate"},
        ["cut_002", "cut_003"],
        "OVERLAY_ED10J",
    ),
    "ed10w_review_pack": (
        {
            "typography_decoration_candidate_id": "ed10l_keifont_pop_dialogue_candidate",
            "proof_profile": "ed10w_subtitle_presentation_review_pack",
        },
        ["cut_008"],
        "OVERLAY_ED10W",
    ),
}
OVERLAY_DIGESTS = {
    "OVERLAY_DEFAULT": "3bba85e1c912419c3732add51c1d7dc5936718cf9289ae3c0e5bc9fc0ffa7d0f",
    "OVERLAY_ED10G": "6526a6abb22f98d5ab157823ae0789f5af20bfa9cd181b2a643d9e4dd1ccc54f",
    "OVERLAY_ED10I": "90a018dfd65409740ead79ffbfbe0ea49c6e8bc78af2ea79183df8ec1ee09136",
    "OVERLAY_ED10J": "3afe2a05407178ff97aeda415b7133d2ec971a0b2c11a77fc6ee89eb420999f5",
    "OVERLAY_ED10W": "099abb9a93709c8ddb84b632e36b3e110315eb20410fd33916f7a7ed70ff1732",
}


def _overlay_tree_sha(root: Path) -> dict[str, str]:
    import re

    pattern = re.compile(rb"[^\"'\s<>=|,;]*" + OVERLAY_ROOT_TOKEN.encode("ascii"))
    digests = {}
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        data = pattern.sub(b"<ROOT>", path.read_bytes())
        digests[path.relative_to(root).as_posix()] = hashlib.sha256(data).hexdigest()
    return digests


@pytest.mark.parametrize("cwd_mode", ["empty_cwd", "cwd_holds_same_relative_paths"])
@pytest.mark.parametrize("case", sorted(OVERLAY_PROFILE_CASES))
def test_overlay_proof_outputs_are_unchanged(
    case: str, cwd_mode: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The readback must not depend on the process cwd: a checkout that holds
    # real episodes/ at the same relative paths once flipped artifact_exists.
    from tests import test_subtitle_overlay_visual_proof as overlay_tests

    kwargs, target_cuts, digest_key = OVERLAY_PROFILE_CASES[case]
    monkeypatch.setattr(overlay, "_now", lambda: "2026-01-01T00:00:00+00:00")
    if kwargs.get("proof_profile"):
        monkeypatch.setattr(
            overlay,
            "_resolve_candidate_font",
            lambda candidate: ("Keifont", "C:/fonts/keifont.ttf", "candidate_primary_font_file_found"),
        )
    root = tmp_path / OVERLAY_ROOT_TOKEN
    root.mkdir()
    empty_cwd = tmp_path / "empty_cwd"
    empty_cwd.mkdir()
    monkeypatch.chdir(root if cwd_mode == "cwd_holds_same_relative_paths" else empty_cwd)
    episode_dir = overlay_tests._write_episode(root)
    overlay.build_subtitle_overlay_visual_proof(
        episode_dir=episode_dir,
        review_dir=episode_dir / "review" / "jp_pilot01r3_cut_review",
        target_cut_ids=target_cuts,
        ffmpeg_path="fake-ffmpeg",
        ffprobe_path="fake-ffprobe",
        base_dir=root,
        runner=overlay_tests._fake_runner,
        **kwargs,
    )
    assert _canonical_sha(_overlay_tree_sha(episode_dir)) == OVERLAY_DIGESTS[digest_key]
