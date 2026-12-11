"""ED-14: measure time offsets between recordings of the same event."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.integrations.render.multicam_director import MulticamDirectorError, sync_multicam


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
    args = parser.parse_args(argv)
    try:
        result = sync_multicam(
            sources_path=args.sources,
            output_path=args.output,
            ffmpeg_path=args.ffmpeg,
            ffprobe_path=args.ffprobe,
            base_dir=Path.cwd(),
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
