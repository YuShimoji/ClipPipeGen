"""ED-20: long-stream cut selection packet (pause blocks, signals, commands)."""

from __future__ import annotations

import hashlib
import json
import shlex
from pathlib import Path

import pytest

from src.cli.main import main
from src.pipeline.cut_selection_packet import (
    CutSelectionPacketError,
    build_cut_selection_packet,
    render_cut_selection_html,
    write_packet,
)
from src.pipeline.edit_pack import build_skeleton, load_edit_pack, save_edit_pack
from src.pipeline.transcript import build_transcript, save_transcript


EPISODE = "ep_csp_001"


def _transcript(rows: list[tuple[float, float, str]], episode_id: str = EPISODE) -> dict:
    return build_transcript(
        episode_id,
        source_audio_path=f"episodes/{episode_id}/materials/src_audio_001/source.wav",
        language="ja",
        stt_engine="fake",
        segments=[
            {
                "id": f"seg_{index:03d}",
                "start_seconds": start,
                "end_seconds": end,
                "text": text,
                "confidence": 0.9,
            }
            for index, (start, end, text) in enumerate(rows, start=1)
        ],
    )


def _ranges(packet: dict) -> list[tuple[float, float]]:
    return [(b["start_seconds"], b["end_seconds"]) for b in packet["blocks"]]


def test_blocks_split_at_pauses_once_minimum_length_is_reached() -> None:
    transcript = _transcript(
        [
            (0.0, 10.0, "a"),
            (10.5, 21.0, "b"),
            (25.0, 35.0, "c"),  # 4.0s pause after 21s of speech -> new block
            (35.5, 46.0, "d"),
            (47.0, 50.0, "e"),  # 1.0s pause -> same block
        ]
    )
    packet = build_cut_selection_packet(transcript)
    assert _ranges(packet) == [(0.0, 21.0), (25.0, 50.0)]
    assert packet["blocks"][1]["gap_before_seconds"] == 4.0
    assert packet["blocks"][0]["gap_before_seconds"] is None


def test_pause_before_minimum_length_does_not_split() -> None:
    transcript = _transcript([(0.0, 5.0, "a"), (10.0, 15.0, "b"), (15.5, 30.0, "c")])
    packet = build_cut_selection_packet(transcript)
    assert _ranges(packet) == [(0.0, 30.0)]
    assert packet["blocks"][0]["speech_ratio"] == pytest.approx(24.5 / 30.0, abs=1e-3)


def test_overlong_run_splits_at_its_widest_pause() -> None:
    transcript = _transcript(
        [
            (0.0, 10.0, "a"),
            (10.5, 20.0, "b"),
            (21.0, 30.0, "c"),
            (32.0, 40.0, "d"),  # widest pause (2.0s) after the minimum
            (40.5, 50.0, "e"),
            (51.0, 60.0, "f"),
            (60.5, 70.0, "g"),  # pushes the run past max_block_seconds
        ]
    )
    packet = build_cut_selection_packet(
        transcript, gap_seconds=3.0, min_block_seconds=20.0, max_block_seconds=60.0
    )
    assert _ranges(packet) == [(0.0, 30.0), (32.0, 70.0)]


def test_short_tail_merges_into_previous_block() -> None:
    transcript = _transcript([(0.0, 10.0, "a"), (10.5, 25.0, "b"), (30.0, 35.0, "c")])
    packet = build_cut_selection_packet(transcript)
    assert _ranges(packet) == [(0.0, 35.0)]


def test_rejected_and_empty_segments_are_ignored() -> None:
    transcript = _transcript([(0.0, 10.0, "a"), (10.5, 25.0, "b"), (26.0, 40.0, "c")])
    transcript["segments"][2]["review_status"] = "rejected"
    packet = build_cut_selection_packet(transcript)
    assert _ranges(packet) == [(0.0, 25.0)]
    assert packet["totals"]["segment_count"] == 2


def test_signals_count_reaction_tags_and_prefer_block_specific_words() -> None:
    transcript = _transcript(
        [
            (0.0, 10.0, "[笑い] 赤木が麻雀を打つ配信"),
            (10.5, 22.0, "赤木の話 [笑い]"),
            (30.0, 40.0, "ポケモンを捕まえる配信"),
            (40.5, 55.0, "ポケモン図鑑"),
        ]
    )
    packet = build_cut_selection_packet(transcript)
    first, second = packet["blocks"]
    assert first["reaction_tags"] == {"笑い": 2}
    assert second["reaction_tags"] == {}
    assert first["distinctive_words"][0] == "赤木"
    assert "麻雀" in first["distinctive_words"]
    assert second["distinctive_words"][0] == "ポケモン"
    # A word every block uses carries no signal.
    assert all("配信" not in b["distinctive_words"] for b in packet["blocks"])
    assert first["excerpt_head"][0] == "赤木が麻雀を打つ配信"


def test_packet_selects_nothing_and_keeps_boundaries_closed() -> None:
    packet = build_cut_selection_packet(_transcript([(0.0, 30.0, "a")]))
    assert packet["schema_version"] == "clippipegen.cut_selection_packet.v1"
    assert packet["boundaries"] == {
        "selection_owner": "human_or_agent_via_add_cut_candidate",
        "packet_selects_or_ranks_for_acceptance": False,
        "editorial_acceptance": False,
        "rights_clearance": False,
        "production_or_publication": False,
    }
    assert "<edit_pack.json>" in packet["blocks"][0]["add_cut_candidate_command"]


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"min_block_seconds": 60.0, "max_block_seconds": 60.0}, "min_block_seconds"),
        ({"gap_seconds": -1.0}, "positive"),
    ],
)
def test_invalid_block_parameters_are_rejected(kwargs: dict, message: str) -> None:
    with pytest.raises(CutSelectionPacketError, match=message):
        build_cut_selection_packet(_transcript([(0.0, 30.0, "a")]), **kwargs)


def test_edit_pack_must_match_episode_and_be_valid() -> None:
    transcript = _transcript([(0.0, 30.0, "a")])
    with pytest.raises(CutSelectionPacketError, match="episode_id mismatch"):
        build_cut_selection_packet(transcript, edit_pack=build_skeleton("other_episode"))
    with pytest.raises(CutSelectionPacketError, match="edit_pack invalid"):
        build_cut_selection_packet(transcript, edit_pack={"episode_id": EPISODE})


def test_existing_cuts_are_marked_and_generated_command_records_a_cut(tmp_path: Path) -> None:
    transcript = _transcript(
        [(0.0, 10.0, "前半"), (10.5, 21.0, "前半続き"), (25.0, 35.0, "後半"), (35.5, 50.0, "後半続き")]
    )
    pack_path = tmp_path / "pack dir" / "edit_pack.json"
    save_edit_pack(build_skeleton(EPISODE), pack_path)
    pack_ref = str(pack_path).replace("\\", "/")
    assert main(
        [
            "add-cut-candidate",
            "--edit-pack",
            pack_ref,
            "--start-seconds",
            "2",
            "--end-seconds",
            "12",
            "--select",
        ]
    ) == 0
    before = hashlib.sha256(pack_path.read_bytes()).hexdigest()

    packet = build_cut_selection_packet(
        transcript, edit_pack=load_edit_pack(pack_path), edit_pack_path=pack_ref
    )
    first, second = packet["blocks"]
    assert [c["selected"] for c in first["existing_cuts"]] == [True]
    assert second["existing_cuts"] == []
    assert hashlib.sha256(pack_path.read_bytes()).hexdigest() == before

    argv = shlex.split(second["add_cut_candidate_command"])
    assert argv[:5] == ["uv", "run", "python", "-m", "src.cli.main"]
    assert argv[argv.index("--edit-pack") + 1] == pack_ref  # quoted despite the space
    assert main(argv[5:]) == 0
    pack = load_edit_pack(pack_path)
    added = pack["cut_candidates"][-1]
    assert (added["start_seconds"], added["end_seconds"]) == (25.0, 50.0)
    assert added["id"] in pack["selected_cut_ids"]
    assert added["reason"].startswith("blk_002")


def test_html_escapes_transcript_text_and_offers_selection_tray() -> None:
    transcript = _transcript([(0.0, 30.0, '<script>alert("x")</script> 字幕')])
    page = render_cut_selection_html(build_cut_selection_packet(transcript))
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert" in page
    assert 'class=pick' in page and 'aria-label="blk_001 を選ぶ"' in page


def test_write_packet_refuses_to_overwrite_without_force(tmp_path: Path) -> None:
    packet = build_cut_selection_packet(_transcript([(0.0, 30.0, "a")]))
    paths = write_packet(packet, tmp_path / "out")
    assert json.loads(paths["json"].read_text(encoding="utf-8"))["totals"]["block_count"] == 1
    with pytest.raises(CutSelectionPacketError, match="--force"):
        write_packet(packet, tmp_path / "out")
    write_packet(packet, tmp_path / "out", force=True)


def test_cli_writes_packet_and_reports_errors(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    transcript_path = tmp_path / "transcript.json"
    save_transcript(_transcript([(0.0, 10.0, "a"), (10.5, 21.0, "b"), (25.0, 50.0, "c")]), transcript_path)
    out_dir = tmp_path / "packet"
    code = main(
        [
            "build-cut-selection-packet",
            "--transcript",
            str(transcript_path),
            "--output-dir",
            str(out_dir),
            "--format",
            "json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["block_count"] == 2
    assert Path(payload["packet_html"]).is_file()
    packet = json.loads((out_dir / "cut_selection_packet.json").read_text(encoding="utf-8"))
    assert packet["transcript"]["sha256"] == hashlib.sha256(transcript_path.read_bytes()).hexdigest()

    assert main(
        ["build-cut-selection-packet", "--transcript", str(transcript_path), "--output-dir", str(out_dir)]
    ) == 1
    assert "--force" in capsys.readouterr().err
    assert main(
        [
            "build-cut-selection-packet",
            "--transcript",
            str(tmp_path / "missing.json"),
            "--output-dir",
            str(tmp_path / "other"),
        ]
    ) == 1
