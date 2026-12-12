"""ED-14: measure time offsets between recordings of the same event."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.integrations.render.multicam_director import MulticamDirectorError, sync_multicam
from src.pipeline.multicam_sync import SyncThresholds


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="sync-multicam",
        description=(
            "Decode each participant's recording and estimate its offset against a "
            "reference recording from shared sound. Writes a new sync JSON."
        ),
    )
    parser.add_argument("--sources", required=True, type=Path, help="clippipegen.ed14.multicam_sources.v1 JSON")
    parser.add_argument("--output", required=True, type=Path, help="new sync JSON path (never overwritten)")
    parser.add_argument("--ffmpeg")
    parser.add_argument("--ffprobe")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument(
        "--max-spread-seconds",
        type=float,
        default=SyncThresholds.max_spread_seconds,
        help=(
            "largest spread between accepted window offsets still reported as aligned. "
            "Voice-chat collabs measure two values (who is speaking decides the direction "
            "of the chat delay), so their spread is about twice the one-way delay."
        ),
    )
    args = parser.parse_args(argv)
    if args.max_spread_seconds <= 0:
        parser.error("--max-spread-seconds must be positive")
    try:
        result = sync_multicam(
            sources_path=args.sources,
            output_path=args.output,
            ffmpeg_path=args.ffmpeg,
            ffprobe_path=args.ffprobe,
            base_dir=Path.cwd(),
            thresholds=SyncThresholds(max_spread_seconds=args.max_spread_seconds),
        )
    except MulticamDirectorError as exc:
        print(f"sync-multicam failed at {exc.stage}: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"{result['status']}: reference {result['reference_source_id']}")
        for source in result["sources"]:
            print(
                f"  {source['source_id']}: offset={source.get('offset_seconds')} "
                f"status={source['status']} windows={source.get('accepted_windows', '-')}/"
                f"{source.get('measured_windows', '-')} spread={source.get('spread_seconds')}"
            )
        print(f"sync: {args.output}")
    return 0 if result["status"] == "aligned" else 3
