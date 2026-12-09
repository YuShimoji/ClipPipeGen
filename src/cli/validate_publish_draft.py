"""validate-publish-draft subcommand: PB-01 publish_draft.json の検証。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.pipeline.publish_draft import load_publish_draft, validate_publish_draft


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="validate-publish-draft",
        description="Validate publish_draft.json (schema, YouTube limits, file hashes).",
    )
    parser.add_argument("--publish-draft", required=True)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    path = Path(args.publish_draft)
    draft = load_publish_draft(path)
    issues = validate_publish_draft(draft, draft_dir=path.parent)
    errors = [i for i in issues if i.severity == "error"]

    if args.format == "json":
        json.dump(
            {
                "ok": not errors,
                "issues": [i.to_dict() for i in issues],
                "privacy_status": (draft.get("status") or {}).get("privacyStatus"),
                "rights_binding_state": (draft.get("rights") or {}).get("binding_state"),
            },
            sys.stdout,
            ensure_ascii=False,
            indent=2,
        )
        sys.stdout.write("\n")
    else:
        print("publish_draft: OK" if not errors else f"publish_draft: {len(errors)} error(s)")
        for i in issues:
            print(f"  [{i.severity}] {i.code} @ {i.field}: {i.message}")
    return 0 if not errors else 1
