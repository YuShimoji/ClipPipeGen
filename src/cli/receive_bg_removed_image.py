"""receive-bg-removed-image subcommand (INT-03).

Registers a background-removed PNG (made by hand or by any tool) as a
`character_image/transparent_png` material derived from an existing ledger
material. The sidecar inherits the original's license / usage conditions /
restrictions / attribution, and the PNG alpha is measured as readback.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.pipeline.material_derivation import DerivedRequest, plan_derived, register_derived
from src.pipeline.material_ledger import LedgerError


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--root", default="episodes")
    parser.add_argument("--original-material-id", required=True, help="ledger material the image was cut from")
    parser.add_argument("--material-id", required=True, help="new material id")
    parser.add_argument(
        "--intended-use",
        action="append",
        help="intended use (repeatable, default thumbnail)",
    )
    parser.add_argument("--registered-by", default="tool:receive_bg_removed_image")
    parser.add_argument("--notes", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true", help="replace an existing material id")
    parser.add_argument("--format", choices=("text", "json"), default="text")


def transparent_request(args: argparse.Namespace, *, file: Path, tool: str, extra: dict | None = None) -> DerivedRequest:
    return DerivedRequest(
        episode_dir=Path(args.root) / args.episode_id,
        original_material_id=args.original_material_id,
        material_id=args.material_id,
        file=file,
        derivation_kind="background_removed",
        tool=tool,
        kind="character_image",
        subkind="transparent_png",
        intended_uses=args.intended_use or ["thumbnail"],
        registered_by=args.registered_by,
        notes=args.notes,
        extra=extra,
        force=args.force,
    )


def print_result(payload: dict, fmt: str) -> None:
    if fmt == "json":
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2, default=str)
        sys.stdout.write("\n")
        return
    for key in ("material_id", "file_path", "kind", "subkind", "hash_sha256"):
        if key in payload:
            print(f"{key}: {payload[key]}")
    readback = payload.get("alpha_readback")
    if isinstance(readback, dict) and readback.get("decoded"):
        print(
            f"alpha_readback: transparent_ratio={readback['transparent_ratio']} "
            f"translucent={readback['translucent_pixel_count']} opaque={readback['opaque_pixel_count']}"
        )
    for issue in payload.get("issues", []):
        print(f"issue: {issue}")
    for warning in payload.get("warnings", []):
        print(f"warning: {warning}", file=sys.stderr)


def dry_run_payload(request: DerivedRequest) -> dict:
    plan = plan_derived(request)
    return {
        "dry_run": True,
        "ok": plan["ok"],
        "issues": plan["issues"],
        "material_id": request.material_id,
        "file_path": plan["target_path"].as_posix(),
        "kind": request.kind,
        "subkind": request.subkind,
    }


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="receive-bg-removed-image",
        description="Register a background-removed PNG derived from an existing ledger material.",
    )
    add_common_arguments(parser)
    parser.add_argument("--file", required=True, help="background-removed PNG")
    parser.add_argument("--tool", default="manual", help="tool that removed the background (readback)")
    args = parser.parse_args(argv)
    request = transparent_request(args, file=Path(args.file), tool=args.tool)
    if Path(args.file).suffix.lower() != ".png":
        print("receive-bg-removed-image failed: --file must be a .png", file=sys.stderr)
        return 1
    if args.dry_run:
        payload = dry_run_payload(request)
        print_result(payload, args.format)
        return 0 if payload["ok"] else 1
    try:
        payload = register_derived(request)
    except LedgerError as exc:
        print(f"receive-bg-removed-image failed: {exc}", file=sys.stderr)
        return 1
    print_result(payload, args.format)
    return 0
