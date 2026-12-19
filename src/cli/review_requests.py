"""request-review / attach-review-copy / withdraw-review-request / review-requests-status."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from src.pipeline.review_requests import (
    ReviewRequestError,
    attach_review_copy,
    build_status,
    open_request,
    withdraw_request,
)


def _emit(result: dict[str, Any]) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _fail(prog: str, exc: ReviewRequestError) -> int:
    _emit({"ok": False, "code": exc.code, "error": str(exc)})
    print(f"{prog}: {exc}", file=sys.stderr)
    return 2


def run_request(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="request-review",
        description=(
            "Open a review request on the current bytes of one file. It is not put to the person "
            "until attach-review-copy proves the same bytes are on Drive. --provisional lets later "
            "steps proceed on that verdict until the real one is recorded."
        ),
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--subject", required=True, help="file the verdict is about (e.g. an output MP4)")
    parser.add_argument("--question", required=True)
    parser.add_argument("--kind", default="editorial", help="record-decision kind that answers it")
    parser.add_argument("--options", default="accept,bounded_repair,reject")
    parser.add_argument("--provisional", help="verdict the work proceeds on until answered")
    parser.add_argument("--provisional-reason", default="")
    parser.add_argument("--blocks", action="append", default=[], help="later step that leans on this verdict (repeatable)")
    parser.add_argument("--required", action="store_true", help="remind when still unanswered after --remind-after-days")
    parser.add_argument("--remind-after-days", type=int, default=1)
    parser.add_argument("--expire-after-days", type=int, default=1, help="with --provisional: stop asking after this many days and keep the provisional verdict")
    parser.add_argument("--opened-by", required=True)
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    try:
        req = open_request(
            episode_dir=args.episode_dir, base_dir=args.base_dir, subject_path=args.subject, question=args.question,
            kind=args.kind, options=[o.strip() for o in args.options.split(",") if o.strip()], opened_by=args.opened_by,
            provisional=args.provisional, provisional_reason=args.provisional_reason, blocks=args.blocks,
            required=args.required, remind_after_days=args.remind_after_days, expire_after_days=args.expire_after_days,
        )
    except ReviewRequestError as exc:
        return _fail("request-review", exc)
    _emit({"ok": True, "request": req, "note": "not askable until attach-review-copy verifies the Drive copy"})
    return 0


def run_attach(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="attach-review-copy",
        description="Re-hash the Drive-synced copy (e.g. Google Drive for desktop) and make the request askable.",
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--copy-path", required=True, help="local path of the Drive-synced copy")
    parser.add_argument("--drive-locator", required=True, help="where the person opens it, e.g. マイドライブ/video-generation/ClipPipeGen/…")
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    try:
        req = attach_review_copy(
            episode_dir=args.episode_dir, base_dir=args.base_dir, request_id=args.request_id,
            copy_path=args.copy_path, drive_locator=args.drive_locator,
        )
    except ReviewRequestError as exc:
        return _fail("attach-review-copy", exc)
    _emit({"ok": True, "request": req})
    return 0


def run_withdraw(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="withdraw-review-request", description="Stop asking (history is kept).")
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--request-id", required=True)
    parser.add_argument("--reason", required=True)
    parser.add_argument("--by", required=True)
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    try:
        req = withdraw_request(episode_dir=args.episode_dir, base_dir=args.base_dir, request_id=args.request_id, reason=args.reason, by=args.by)
    except ReviewRequestError as exc:
        return _fail("withdraw-review-request", exc)
    _emit({"ok": True, "request": req})
    return 0


def run_status(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="review-requests-status",
        description="What to ask now, what is void (no Drive copy / subject changed), what proceeds provisionally, what was overturned.",
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    base = Path(args.base_dir).resolve()
    ep_dir = Path(args.episode_dir)
    ep_dir = ep_dir if ep_dir.is_absolute() else base / ep_dir
    try:
        _emit(build_status(ep_dir, base))
    except ReviewRequestError as exc:
        return _fail("review-requests-status", exc)
    return 0
