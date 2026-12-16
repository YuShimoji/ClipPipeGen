"""OUT-15: render one timeline with the production subtitle and encode profile."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.integrations.render import production_render
from src.integrations.render.production_subtitles import (
    EMOJI_POLICIES,
    ProductionSubtitleError,
)


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="render-production",
        description=(
            "Burn the ED-21 production subtitles into one single-source timeline and "
            "encode with the YouTube recommended settings. Writes "
            "production_render_receipt.json; acceptance stays a human record (OUT-16)."
        ),
    )
    parser.add_argument(
        "--package",
        type=Path,
        help="OUT-12/OUT-13 package dir with timeline_ir.json, caption_readback.json, "
        "provenance_snapshot.json.",
    )
    parser.add_argument(
        "--edit-pack", type=Path,
        help="Use selected cuts and source-time subtitles from edit_pack.json with --source.",
    )
    parser.add_argument("--timeline", type=Path)
    parser.add_argument("--captions", type=Path, help="caption_readback.json or .srt (output time)")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--cut", action="append", dest="cut_ids", help="Render only these cut ids.")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--subtitle-profile", type=Path)
    parser.add_argument("--emoji-policy", choices=EMOJI_POLICIES)
    parser.add_argument("--font-dir", action="append", type=Path, dest="font_dirs")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--ffmpeg")
    parser.add_argument("--ffprobe")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    root = Path.cwd()
    expected_sha = None
    if args.edit_pack is not None:
        if not args.source or args.package or args.timeline or args.captions or args.cut_ids:
            parser.error("--edit-pack requires --source and replaces --package, --timeline, --captions and --cut")
        timeline = captions = None
        source = args.source
    elif args.package is not None:
        try:
            inputs = production_render.load_package_inputs(args.package, root=root)
        except production_render.ProductionRenderError as exc:
            print(f"render-production failed at {exc.stage}: {exc}", file=sys.stderr)
            return 2
        timeline = args.timeline or inputs["timeline_path"]
        captions = args.captions or inputs["caption_path"]
        source = args.source or inputs["source_path"]
        expected_sha = None if args.source else inputs["expected_source_sha256"]
    else:
        timeline, captions, source = args.timeline, args.captions, args.source
        if timeline is None or captions is None or source is None:
            parser.error("give --package, --edit-pack --source, or --timeline --captions --source")

    try:
        result = production_render.render_production(
            source_path=source,
            timeline_path=timeline,
            caption_path=captions,
            edit_pack_path=args.edit_pack,
            output_dir=args.output_dir,
            root=root,
            expected_source_sha256=expected_sha,
            cut_ids=args.cut_ids,
            subtitle_profile_path=args.subtitle_profile,
            emoji_policy=args.emoji_policy,
            font_dirs=args.font_dirs,
            force=args.force,
            ffmpeg_path=args.ffmpeg,
            ffprobe_path=args.ffprobe,
        )
    except production_render.ProductionRenderError as exc:
        print(f"render-production failed at {exc.stage}: {exc}", file=sys.stderr)
        return 2
    except ProductionSubtitleError as exc:
        print(f"render-production failed at subtitles: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(
            f"{result['validation_status']}: {result['final_video']} "
            f"(sha256 {result['video_sha256'][:16]}…, emoji={result['emoji_policy']})"
        )
        if result["failed_checks"]:
            print(f"failed checks: {', '.join(result['failed_checks'])}")
        print(f"receipt: {result['receipt']}")
    return 0 if result["validation_status"] == "passed" else 1
