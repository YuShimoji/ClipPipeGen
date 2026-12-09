"""extract-source-frame subcommand (INT-03).

Captures one PNG frame from a registered source_video with FFmpeg and
registers it as `other/video_frame_png` (reference_only) derived from that
video. The frame is the usual original for remove-background.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from src.cli.receive_bg_removed_image import print_result
from src.integrations.asset_fetch.ffmpeg_frame import FrameCaptureError, capture_frame
from src.pipeline.material_derivation import DerivedRequest, find_material, register_derived
from src.pipeline.material_ledger import LedgerError, load_ledger


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="extract-source-frame",
        description="Capture one PNG frame from a ledger source_video and register it as a derived material.",
    )
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--root", default="episodes")
    parser.add_argument("--video-material-id", required=True)
    parser.add_argument("--at", type=float, required=True, help="time in seconds")
    parser.add_argument("--material-id", required=True)
    parser.add_argument("--ffmpeg-path")
    parser.add_argument("--registered-by", default="tool:extract_source_frame")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    episode_dir = Path(args.root) / args.episode_id
    try:
        video = find_material(load_ledger(episode_dir / "material_ledger.json"), args.video_material_id)
    except (LedgerError, OSError) as exc:
        print(f"extract-source-frame failed: {exc}", file=sys.stderr)
        return 1
    if video.get("kind") != "source_video":
        print(
            f"extract-source-frame failed: {args.video_material_id} is kind {video.get('kind')!r}, not source_video",
            file=sys.stderr,
        )
        return 1

    with tempfile.TemporaryDirectory(prefix="frame_") as work:
        frame = Path(work) / f"{args.material_id}.png"
        try:
            readback = capture_frame(
                video=Path(str(video.get("file_path") or "")),
                at_seconds=args.at,
                output=frame,
                ffmpeg_path=args.ffmpeg_path,
            )
            payload = register_derived(
                DerivedRequest(
                    episode_dir=episode_dir,
                    original_material_id=args.video_material_id,
                    material_id=args.material_id,
                    file=frame,
                    derivation_kind="frame_capture",
                    tool="ffmpeg",
                    kind="other",
                    subkind="video_frame_png",
                    intended_uses=["reference_only"],
                    registered_by=args.registered_by,
                    extra={"at_seconds": readback["at_seconds"], "ffmpeg": readback},
                    force=args.force,
                )
            )
        except (FrameCaptureError, LedgerError) as exc:
            print(f"extract-source-frame failed: {exc}", file=sys.stderr)
            return 1
    print_result(payload, args.format)
    return 0
