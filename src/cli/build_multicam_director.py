"""ED-14: render one multi-camera edit from a plan in event time."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.integrations.render.multicam_director import MulticamDirectorError, build_multicam_director
from src.pipeline.editorial_decision import record_decision_command


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="build-multicam-director",
        description=(
            "Switch between participants' cameras per segment using offsets from "
            "sync-multicam, and render one MP4 for human editorial review."
        ),
    )
    parser.add_argument("--plan", required=True, type=Path, help="clippipegen.ed14.multicam_plan.v1 JSON")
    parser.add_argument("--sync", required=True, type=Path, help="sync JSON written by sync-multicam")
    parser.add_argument("--output-dir", required=True, type=Path, help="new directory (must not exist)")
    parser.add_argument("--ffmpeg")
    parser.add_argument("--ffprobe")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        result = build_multicam_director(
            plan_path=args.plan,
            sync_path=args.sync,
            output_dir=args.output_dir,
            ffmpeg_path=args.ffmpeg,
            ffprobe_path=args.ffprobe,
            base_dir=Path.cwd(),
        )
    except MulticamDirectorError as exc:
        print(f"build-multicam-director failed at {exc.stage}: {exc}", file=sys.stderr)
        return 2
    payload = {key: str(value) if isinstance(value, Path) else value for key, value in result.items()}
    payload["record_decision_command"] = record_decision_command(args.output_dir)
    if args.format == "json":
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(
            f"{result['state']}: {result['duration_seconds']:.2f}s / {result['segment_count']} segments / "
            f"{result['view_switch_count']} camera switches"
        )
        print(f"sha256: {result['final_video_sha256']}")
        print(f"video: {result['final_video']}")
        print(f"record: {payload['record_decision_command']}")
    return 0
