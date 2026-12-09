"""SH-11 record-decision / verify-decision: shared human decision receipts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.pipeline.decision_receipt import (
    DecisionError,
    list_decision_kinds,
    parse_subject,
    record_decision,
    verify_decision,
)

EXIT_REFUSED = 1


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="record-decision",
        description=(
            "Bind one human verdict to the SHA-256 of exact subject files and write an "
            "immutable receipt. Refuses only on hash mismatch, an existing receipt, or "
            "input that cannot form a receipt. Rights values never block a record."
        ),
    )
    parser.add_argument("--kind", help="decision kind (see --list-kinds)")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--decision", help="decision JSON file (verdict, reviewer, reviewed_at, notes, dimensions, scope)")
    source.add_argument("--decision-inline", help="decision JSON as a string (used by the GUI form)")
    parser.add_argument("--subject", action="append", default=[], help="role=path; repeat per subject")
    parser.add_argument("--expect-sha256", action="append", default=[], help="role=sha256 the subject must match")
    parser.add_argument("--output", help="receipt path (.json); must not exist")
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--dry-run", action="store_true", help="build the receipt without writing it")
    parser.add_argument("--list-kinds", action="store_true", help="print the kind registry and exit")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args(argv)

    if args.list_kinds:
        print(json.dumps(list_decision_kinds(), ensure_ascii=False, indent=2))
        return 0
    if not args.kind or not args.output:
        parser.error("--kind and --output are required")
    if not args.decision and not args.decision_inline:
        parser.error("one of --decision or --decision-inline is required")

    try:
        if args.decision:
            decision_path = Path(args.decision)
            if not decision_path.is_absolute():
                decision_path = Path(args.base_dir) / decision_path
            decision = _load_json(decision_path.read_text(encoding="utf-8"), "--decision")
            source_label = str(args.decision).replace("\\", "/")
        else:
            decision = _load_json(args.decision_inline, "--decision-inline")
            source_label = "inline"
        subjects = [parse_subject(value) for value in args.subject]
        expected = dict(parse_subject(value) for value in args.expect_sha256)
        result = record_decision(
            kind=args.kind,
            decision=decision,
            subjects=subjects,
            expected_sha256=expected,
            output_path=args.output,
            base_dir=args.base_dir,
            decision_source=source_label,
            dry_run=args.dry_run,
        )
    except (DecisionError, OSError) as exc:
        code = getattr(exc, "code", "io_error")
        _emit_refusal(args.format, code, str(exc))
        return EXIT_REFUSED

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        receipt = result["receipt"]
        print(f"state: {result['state']}")
        print(f"kind: {receipt['kind']} ({receipt['feature_id']})")
        print(f"verdict: {receipt['decision']['verdict']}")
        if "scope" in receipt["decision"]:
            print(f"scope: {receipt['decision']['scope']}")
        print(f"reviewer: {receipt['decision']['reviewer']}")
        for subject in receipt["subjects"]:
            print(f"subject[{subject['role']}]: {subject['path']} sha256={subject['sha256']}")
        print(f"receipt: {result['receipt_path']}")
        print(f"receipt_self_sha256: {receipt['receipt_self_sha256']}")
    return 0


def run_verify(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="verify-decision",
        description="Re-hash the subjects of a decision receipt: exit 0 current, 1 stale, 2 invalid.",
    )
    parser.add_argument("--receipt", required=True)
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args(argv)

    try:
        result = verify_decision(receipt_path=args.receipt, base_dir=args.base_dir)
    except DecisionError as exc:
        _emit_refusal(args.format, exc.code, str(exc))
        return 2

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"state: {result['state']}")
        print(f"reason: {result['reason']}")
        if result.get("kind"):
            print(f"kind: {result['kind']} verdict={result.get('verdict')} reviewer={result.get('reviewer')}")
        for subject in result.get("subjects") or []:
            mark = "ok" if subject["match"] else ("missing" if not subject["exists"] else "changed")
            print(f"subject[{subject['role']}]: {mark} {subject['path']}")
    return {"current": 0, "stale": 1}.get(result["state"], 2)


def _load_json(text: str, label: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise DecisionError("invalid_input", f"{label} is not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise DecisionError("invalid_input", f"{label} must be a JSON object")
    return data


def _emit_refusal(fmt: str, code: str, message: str) -> None:
    if fmt == "json":
        print(json.dumps({"state": "refused", "code": code, "message": message}, ensure_ascii=False, indent=2))
    else:
        print(f"refused[{code}]: {message}", file=sys.stderr)
