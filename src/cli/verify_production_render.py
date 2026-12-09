"""OUT-16: read back whether a human accepted one exact production render."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.integrations.render import production_render


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="verify-production-render",
        description=(
            "Check a render-production package: the video still matches its receipt, and "
            "the latest record-decision kind=production_render bound to that sha256. "
            "Exit 0 only when the state is accepted."
        ),
    )
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--base-dir", type=Path, default=Path("."))
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)
    try:
        status = production_render.production_acceptance_status(
            args.package, root=args.base_dir.resolve()
        )
    except production_render.ProductionRenderError as exc:
        print(f"verify-production-render failed: {exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps(status, ensure_ascii=False, indent=2))
    else:
        print(f"{status['state']}: {status['package_dir']} (video {status['video_sha256'][:16]}…)")
        if status["state"] == "pending" and status.get("record_command"):
            print("record with: " + " ".join(status["record_command"]))
    return 0 if status["accepted"] else 1
