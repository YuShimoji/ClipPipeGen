"""upload-youtube subcommand: PB-02〜04 private/unlisted upload → thumbnails.set → upload_receipt.json。

--dry-run は通信せず preflight JSON を出す。実行には本人の rights acceptance 記録
（SH-11 kind=rights_acceptance、publish_draft に束縛）と youtube-auth 済み token が要る。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.cli.youtube_auth import add_credential_args
from src.integrations.youtube.oauth import OAuthError, get_access_token, load_client_config
from src.integrations.youtube.upload import (
    UploadError,
    build_preflight,
    default_receipt_path,
    retry_thumbnail,
    run_upload,
)


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="upload-youtube",
        description=(
            "Upload publish_draft media to YouTube as private/unlisted, set the thumbnail, "
            "and write upload_receipt.json. Requires a current rights acceptance decision."
        ),
    )
    parser.add_argument("--publish-draft", required=True)
    parser.add_argument(
        "--rights-acceptance",
        help="本人の rights acceptance 記録（record-decision kind=rights_acceptance の出力）",
    )
    parser.add_argument(
        "--decision-base-dir",
        default=".",
        help="record-decision を実行した基準フォルダ（既定: 現在のフォルダ。record-decision の既定と同じ）",
    )
    parser.add_argument("--receipt", help="既定: publish_draft と同じフォルダの upload_receipt.json")
    parser.add_argument("--dry-run", action="store_true", help="通信せず preflight JSON を出す")
    parser.add_argument("--allow-reupload", action="store_true", help="upload 済みでも別の動画として送る")
    parser.add_argument("--skip-thumbnail", action="store_true")
    parser.add_argument(
        "--retry-thumbnail",
        action="store_true",
        help="upload 済み receipt に対し thumbnails.set だけをやり直す",
    )
    add_credential_args(parser)
    args = parser.parse_args(argv)

    draft_path = Path(args.publish_draft)
    receipt = Path(args.receipt) if args.receipt else default_receipt_path(draft_path)
    decision = Path(args.rights_acceptance) if args.rights_acceptance else None
    base_dir = Path(args.decision_base_dir)

    if args.dry_run:
        pre = build_preflight(
            draft_path,
            decision_path=decision,
            receipt_path=receipt,
            allow_reupload=args.allow_reupload,
            decision_base_dir=base_dir,
        )
        print(json.dumps(pre, ensure_ascii=False, indent=2))
        return 0 if pre["ready"] else 1

    if not args.client_secrets:
        print("--client-secrets (or $CLIPPIPEGEN_YOUTUBE_CLIENT_SECRETS) is required", file=sys.stderr)
        return 2
    try:
        client = load_client_config(Path(args.client_secrets))
        token_path = Path(args.token)

        def provider() -> str:
            return get_access_token(client, token_path)

        if args.retry_thumbnail:
            record = retry_thumbnail(receipt, access_token_provider=provider)
        else:
            record = run_upload(
                draft_path,
                decision_path=decision,
                access_token_provider=provider,
                receipt_path=receipt,
                allow_reupload=args.allow_reupload,
                skip_thumbnail=args.skip_thumbnail,
                decision_base_dir=base_dir,
            )
    except (OAuthError, UploadError) as exc:
        print(f"upload-youtube failed: {exc}", file=sys.stderr)
        return 1

    video = record.get("video") or {}
    print(
        f"{record['state']}: video {video.get('id')} privacy={video.get('privacyStatus')} "
        f"thumbnail={record['thumbnail_result']['status']} receipt={receipt}"
    )
    return 0 if record["state"] == "uploaded" else 1
