"""youtube-auth subcommand: INT-01 desktop OAuth（本人がブラウザで同意する）と token 状態の表示。"""

from __future__ import annotations

import argparse
import json
import os
import sys
import webbrowser
from pathlib import Path

from src.integrations.youtube.oauth import (
    OAuthError,
    default_token_path,
    ensure_outside_repo,
    load_client_config,
    run_authorization,
    token_status,
)

CLIENT_SECRETS_ENV = "CLIPPIPEGEN_YOUTUBE_CLIENT_SECRETS"
TOKEN_ENV = "CLIPPIPEGEN_YOUTUBE_TOKEN"


def add_credential_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--client-secrets",
        default=os.environ.get(CLIENT_SECRETS_ENV),
        help=f"Google Cloud の「デスクトップ アプリ」client JSON（repo 外。既定: ${CLIENT_SECRETS_ENV}）",
    )
    parser.add_argument(
        "--token",
        default=os.environ.get(TOKEN_ENV) or str(default_token_path()),
        help=f"token の保存先（repo 外。既定: ${TOKEN_ENV} または {default_token_path()}）",
    )


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="youtube-auth",
        description=(
            "Authorize ClipPipeGen to upload to your YouTube channel (desktop OAuth: "
            "loopback redirect + PKCE). The account owner completes consent in the browser."
        ),
    )
    add_credential_args(parser)
    parser.add_argument("--status", action="store_true", help="token の状態だけを表示する（通信しない）")
    parser.add_argument("--no-browser", action="store_true", help="URL を表示するだけでブラウザを開かない")
    parser.add_argument("--timeout", type=float, default=300.0)
    args = parser.parse_args(argv)

    token_path = Path(args.token)
    if args.status:
        print(json.dumps(token_status(token_path), ensure_ascii=False, indent=2))
        return 0

    if not args.client_secrets:
        print(f"--client-secrets (or ${CLIENT_SECRETS_ENV}) is required", file=sys.stderr)
        return 2
    try:
        secrets_path = Path(args.client_secrets)
        ensure_outside_repo(secrets_path, "client secrets")
        client = load_client_config(secrets_path)
        token = run_authorization(
            client,
            token_path,
            timeout=args.timeout,
            open_browser=None if args.no_browser else webbrowser.open,
        )
    except OAuthError as exc:
        print(f"youtube-auth failed: {exc}", file=sys.stderr)
        return 1
    print(f"authorized: token saved to {token_path} (scope={token.get('scope')})")
    return 0
