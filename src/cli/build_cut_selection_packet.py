"""build-cut-selection-packet subcommand: ED-20 long-stream cut selection aid."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.pipeline.cut_selection_packet import (
    CutSelectionPacketError,
    build_cut_selection_packet,
    sha256_file,
    write_packet,
)
from src.pipeline.edit_pack import load_edit_pack
from src.pipeline.transcript import load_transcript


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="build-cut-selection-packet",
        description=(
            "Split transcript.json into pause-bounded topic blocks and write a "
            "JSON/HTML selection aid. It selects nothing; record choices with "
            "add-cut-candidate."
        ),
    )
    parser.add_argument("--transcript", required=True)
    parser.add_argument(
        "--edit-pack",
        help="Optional edit_pack.json: marks overlapping cuts and fills command paths.",
    )
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--gap-seconds", type=float, default=3.0)
    parser.add_argument("--min-block-seconds", type=float, default=20.0)
    parser.add_argument("--max-block-seconds", type=float, default=120.0)
    parser.add_argument("--keyword-count", type=int, default=6)
    parser.add_argument("--force", action="store_true", help="Replace an existing packet.")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    try:
        transcript_path = Path(args.transcript)
        transcript = load_transcript(transcript_path)
        edit_pack = load_edit_pack(args.edit_pack) if args.edit_pack else None
        packet = build_cut_selection_packet(
            transcript,
            transcript_ref={
                "path": str(transcript_path).replace("\\", "/"),
                "sha256": sha256_file(transcript_path),
            },
            edit_pack=edit_pack,
            edit_pack_path=str(args.edit_pack).replace("\\", "/") if args.edit_pack else None,
            gap_seconds=args.gap_seconds,
            min_block_seconds=args.min_block_seconds,
            max_block_seconds=args.max_block_seconds,
            keyword_count=args.keyword_count,
        )
        paths = write_packet(packet, Path(args.output_dir), force=args.force)
    except (OSError, json.JSONDecodeError, CutSelectionPacketError) as exc:
        print(f"build-cut-selection-packet failed: {exc}", file=sys.stderr)
        return 1

    payload = {
        "episode_id": packet["episode_id"],
        **packet["totals"],
        "packet_json": str(paths["json"]).replace("\\", "/"),
        "packet_html": str(paths["html"]).replace("\\", "/"),
    }
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(
            f"{payload['block_count']} blocks over {payload['transcript_end_seconds']:.0f}s "
            f"-> {payload['packet_html']}"
        )
    return 0
