"""remove-material subcommand (MS-01b): archive a ledger entry without deleting files.

The entry stays in material_ledger.json with an `archived` object (when, who,
why), so receipts and derived materials can still resolve it. Files are not
touched. `--restore` clears the flag. Archiving an original that other
materials derive from is reported, not blocked.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.pipeline.material_ledger import load_ledger, save_ledger


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="remove-material",
        description="Archive (not delete) a material ledger entry; files are kept.",
    )
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--root", default="episodes")
    parser.add_argument("--material-id", required=True)
    parser.add_argument("--reason", default="")
    parser.add_argument("--archived-by", default="user:operator")
    parser.add_argument("--restore", action="store_true", help="clear the archived flag")
    args = parser.parse_args(argv)

    ledger_path = Path(args.root) / args.episode_id / "material_ledger.json"
    if not ledger_path.is_file():
        print(f"material_ledger not found: {ledger_path}", file=sys.stderr)
        return 1
    ledger = load_ledger(ledger_path)
    entry = next((m for m in ledger.get("materials", []) if m.get("id") == args.material_id), None)
    if entry is None:
        print(f"material id not found: {args.material_id}", file=sys.stderr)
        return 1
    if args.restore:
        if not entry.pop("archived", None):
            print(f"{args.material_id} is not archived", file=sys.stderr)
            return 1
        print(f"restored: {args.material_id}")
    else:
        if entry.get("archived"):
            print(f"{args.material_id} is already archived", file=sys.stderr)
            return 1
        entry["archived"] = {
            "archived_at": datetime.now(timezone.utc).isoformat(),
            "archived_by": args.archived_by,
            "reason": args.reason,
            "files_kept": True,
        }
        print(f"archived: {args.material_id} (files kept: {entry.get('file_path')})")
        for dependent in _dependents(ledger, args.material_id):
            print(f"warning: {dependent} is derived from {args.material_id}", file=sys.stderr)
    ledger["updated_at"] = datetime.now(timezone.utc).isoformat()
    save_ledger(ledger, ledger_path)
    return 0


def _dependents(ledger: dict, material_id: str) -> list[str]:
    found = []
    for entry in ledger.get("materials", []):
        sidecar_path = Path(str(entry.get("sidecar_path") or ""))
        if entry.get("archived") or not sidecar_path.is_file():
            continue
        try:
            derived = json.loads(sidecar_path.read_text(encoding="utf-8")).get("derived_from") or {}
        except (OSError, json.JSONDecodeError):
            continue
        if derived.get("original_asset_id") == material_id:
            found.append(str(entry.get("id")))
    return found
