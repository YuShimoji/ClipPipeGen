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
