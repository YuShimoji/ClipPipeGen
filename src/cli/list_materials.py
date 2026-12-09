"""list-materials subcommand (MS-01b): show the episode material ledger.

Archived entries (see remove-material) are hidden unless --include-archived.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.pipeline.material_ledger import load_ledger


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="list-materials", description="List materials in an episode ledger.")
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--root", default="episodes")
    parser.add_argument("--kind", action="append", help="filter by kind (repeatable)")
    parser.add_argument("--intended-use", action="append", help="filter by intended use (repeatable)")
    parser.add_argument("--include-archived", action="store_true")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    ledger_path = Path(args.root) / args.episode_id / "material_ledger.json"
    if not ledger_path.is_file():
        print(f"material_ledger not found: {ledger_path}", file=sys.stderr)
        return 1
    ledger = load_ledger(ledger_path)
    rows = []
    for entry in ledger.get("materials", []):
        if not isinstance(entry, dict):
            continue
        if entry.get("archived") and not args.include_archived:
            continue
        if args.kind and entry.get("kind") not in args.kind:
            continue
        uses = entry.get("intended_uses") or []
        if args.intended_use and not set(args.intended_use) & set(uses):
            continue
        file_path = Path(str(entry.get("file_path") or ""))
        derived = None
        sidecar_path = Path(str(entry.get("sidecar_path") or ""))
        if sidecar_path.is_file():
            try:
                derived = (json.loads(sidecar_path.read_text(encoding="utf-8")).get("derived_from") or {}).get(
                    "original_asset_id"
                )
            except (OSError, json.JSONDecodeError):
                derived = None
        rows.append(
            {
                "id": entry.get("id"),
                "kind": entry.get("kind"),
                "subkind": entry.get("subkind"),
                "intended_uses": uses,
                "file_path": entry.get("file_path"),
                "file_exists": file_path.is_file(),
                "byte_size": entry.get("byte_size"),
                "derived_from": derived,
                "archived": bool(entry.get("archived")),
                "registered_at": entry.get("registered_at"),
            }
        )
    hidden = sum(1 for e in ledger.get("materials", []) if isinstance(e, dict) and e.get("archived"))
    if args.format == "json":
        json.dump(
            {"episode_id": args.episode_id, "materials": rows, "archived_hidden": 0 if args.include_archived else hidden},
            sys.stdout,
            ensure_ascii=False,
            indent=2,
        )
        sys.stdout.write("\n")
        return 0
    for row in rows:
        flags = []
        if not row["file_exists"]:
            flags.append("missing-file")
        if row["archived"]:
            flags.append("archived")
        if row["derived_from"]:
            flags.append(f"from:{row['derived_from']}")
        print(
            f"{row['id']}\t{row['kind']}/{row['subkind'] or '-'}\t{','.join(row['intended_uses'])}\t"
            f"{row['file_path']}" + (f"\t[{' '.join(flags)}]" if flags else "")
        )
    print(f"{len(rows)} material(s)" + (f", {hidden} archived hidden" if hidden and not args.include_archived else ""))
    return 0
