"""ED-23: render a multi-stream story plan."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from src.integrations.render import story_compile


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="render-story",
        description="Weave ranges from several streams into one video: topic tag, source date, speaker-coloured captions, "
        "explanation cards and punch-in zooms, all from one plan JSON. Nothing is uploaded or approved.",
    )
    parser.add_argument("--plan", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path, help="new folder; an existing one is refused")
    parser.add_argument("--encoder", choices=("libx264", "h264_nvenc"), default="libx264")
    args = parser.parse_args(argv)
    try:
        receipt = story_compile.render(args.plan, args.output_dir, encoder=args.encoder)
    except (story_compile.StoryPlanError, FileExistsError) as exc:
        print(f"ERROR: {exc}")
        return 2
    print(json.dumps({k: receipt[k] for k in ("status", "problems", "counts", "expected_duration", "render_seconds", "video_sha256")},
                     ensure_ascii=False, indent=2))
    return 0 if receipt["status"] == "succeeded" else 1
