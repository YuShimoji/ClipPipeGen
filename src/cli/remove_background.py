"""remove-background subcommand (INT-04).

Runs rembg (model isnet-anime by default) on an existing ledger image and
registers the result like receive-bg-removed-image. A missing rembg or a
refused model is an error; there is no fallback.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from src.cli.receive_bg_removed_image import (
    add_common_arguments,
    dry_run_payload,
    print_result,
    transparent_request,
)
from src.integrations.bg_removal import rembg_adapter
from src.pipeline.material_derivation import find_material, register_derived
from src.pipeline.material_ledger import LedgerError, load_ledger


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="remove-background",
        description="Remove the background of a ledger image with rembg and register the transparent PNG.",
    )
    add_common_arguments(parser)
    parser.add_argument("--model", default=rembg_adapter.DEFAULT_MODEL)
    parser.add_argument("--rembg-path")
    args = parser.parse_args(argv)
    args.registered_by = (
        args.registered_by if args.registered_by != "tool:receive_bg_removed_image" else "tool:remove_background"
    )
    episode_dir = Path(args.root) / args.episode_id
    try:
        rembg_adapter.check_model(args.model)
        original = find_material(load_ledger(episode_dir / "material_ledger.json"), args.original_material_id)
    except (rembg_adapter.RembgError, LedgerError, OSError) as exc:
        print(f"remove-background failed: {exc}", file=sys.stderr)
        return 1
    source = Path(str(original.get("file_path") or ""))

    if args.dry_run:
        payload = dry_run_payload(transparent_request(args, file=source, tool=f"rembg:{args.model}"))
        binary = rembg_adapter.discover_rembg(args.rembg_path)
        payload["rembg_path"] = str(binary) if binary else None
        if binary is None:
            payload["ok"] = False
            payload["issues"].append("rembg not found; install rembg[cpu,cli] or pass --rembg-path")
        print_result(payload, args.format)
        return 0 if payload["ok"] else 1

    with tempfile.TemporaryDirectory(prefix="rembg_") as work:
        output = Path(work) / f"{args.material_id}.png"
        try:
            readback = rembg_adapter.remove_background(
                source=source, output=output, model=args.model, rembg_path=args.rembg_path
            )
            payload = register_derived(
                transparent_request(args, file=output, tool=str(readback["tool"]), extra={"rembg": readback})
            )
        except (rembg_adapter.RembgError, LedgerError) as exc:
            print(f"remove-background failed: {exc}", file=sys.stderr)
            return 1
    print_result(payload, args.format)
    return 0
