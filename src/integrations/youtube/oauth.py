"""INT-01: Google OAuth 2.0 for desktop apps（loopback redirect＋PKCE S256）。

一次情報（2026-12-09 確認）: https://developers.google.com/identity/protocols/oauth2/native-app
- redirect は http://127.0.0.1:<空きポート>。OOB（手動貼り付け）は廃止。
- PKCE は必須扱い（S256 推奨）。desktop client の client_secret は秘密として扱われない。
- 同意画面が Testing＋External のとき refresh token は 7 日で失効する。

client secret JSON と token は repo の外に置く（repo 内のパスは拒否する）。
"""

from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import secrets
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .transport import HttpTransport, urllib_transport

AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
# videos.insert と thumbnails.set はどちらも youtube.upload で足りる。
DEFAULT_SCOPES = ("https://www.googleapis.com/auth/youtube.upload",)
REFRESH_MARGIN_SECONDS = 120
TESTING_REFRESH_TOKEN_DAYS = 7

REPO_ROOT = Path(__file__).resolve().parents[3]


class OAuthError(RuntimeError):
    """認可・token 交換・保存の失敗。"""


def _now() -> float:
    return time.time()


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def default_token_path() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) / "ClipPipeGen" if base else Path.home() / ".clippipegen"
    return root / "youtube" / "token.json"


def ensure_outside_repo(path: Path, what: str, repo_root: Path = REPO_ROOT) -> None:
    resolved = path.resolve()
    root = repo_root.resolve()
    if resolved == root or root in resolved.parents:
        raise OAuthError(f"{what} must be stored outside the repository: {resolved}")


def load_client_config(path: Path) -> dict[str, Any]:
    """Google Cloud で作った「デスクトップ アプリ」client の JSON を読む。"""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise OAuthError(f"client secrets file not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise OAuthError(f"client secrets file is not JSON: {path}") from exc
    if "installed" not in data:
        kind = next(iter(data), "unknown") if isinstance(data, dict) else "unknown"
        raise OAuthError(f"client type must be 'Desktop app' (installed); got {kind!r}")
    inst = data["installed"]
    if not inst.get("client_id"):
        raise OAuthError("client_id is missing in client secrets")
    return {
        "client_id": inst["client_id"],
        "client_secret": inst.get("client_secret"),
        "auth_uri": inst.get("auth_uri") or AUTH_URI,
        "token_uri": inst.get("token_uri") or TOKEN_URI,
    }


def make_pkce_pair() -> tuple[str, str]:
    """(code_verifier, code_challenge[S256])。verifier は 43〜128 文字の unreserved 文字。"""
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_authorization_url(
    client: dict[str, Any],
    *,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scopes: tuple[str, ...] = DEFAULT_SCOPES,
) -> str:
    params = {
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        # 既存の同意があっても refresh token を確実に受け取る
        "prompt": "consent",
    }
    return f"{client['auth_uri']}?{urllib.parse.urlencode(params)}"


class LoopbackReceiver:
    """127.0.0.1 の空きポートで 1 回だけ認可応答を受ける。"""

    def __init__(self) -> None:
        self.params: dict[str, str] | None = None
        self._event = threading.Event()
        receiver = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                query = urllib.parse.urlparse(self.path).query
                parsed = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
                if "code" not in parsed and "error" not in parsed:
                    self.send_response(404)
                    self.end_headers()
                    return
                receiver.params = parsed
                body = "認可の応答を受け取りました。このタブを閉じて ClipPipeGen へ戻ってください。".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                receiver._event.set()

            def log_message(self, *args: Any) -> None:  # 端末へアクセスログを出さない
                return

        self._server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self.redirect_uri = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> "LoopbackReceiver":
        self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._server.shutdown()
        self._server.server_close()

    def wait(self, timeout: float) -> dict[str, str]:
        if not self._event.wait(timeout):
            raise OAuthError(f"no authorization response within {timeout:.0f}s")
        assert self.params is not None
        return self.params


def _token_request(client: dict[str, Any], form: dict[str, str], transport: HttpTransport) -> dict[str, Any]:
    if client.get("client_secret"):
        form = {**form, "client_secret": client["client_secret"]}
    resp = transport(
        "POST",
        client["token_uri"],
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body=urllib.parse.urlencode(form).encode("ascii"),
    )
    try:
        payload = json.loads(resp.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        payload = {}
    if resp.status != 200 or "access_token" not in payload:
        err = payload.get("error") or f"http_{resp.status}"
        desc = payload.get("error_description") or ""
        raise OAuthError(f"token endpoint refused: {err} {desc}".strip())
    return payload


def _token_record(client: dict[str, Any], payload: dict[str, Any], now: float, previous: dict[str, Any] | None) -> dict[str, Any]:
    refresh = payload.get("refresh_token") or (previous or {}).get("refresh_token")
    refresh_obtained = (
        _iso(now) if payload.get("refresh_token") else (previous or {}).get("refresh_token_obtained_at")
    )
    return {
        "schema_version": "v1",
        "kind": "clippipegen.youtube_oauth_token",
        "client_id": client["client_id"],
        "access_token": payload["access_token"],
        "token_type": payload.get("token_type", "Bearer"),
        "scope": payload.get("scope") or (previous or {}).get("scope"),
        "expires_at": _iso(now + float(payload.get("expires_in", 3600))),
        "refresh_token": refresh,
        "refresh_token_obtained_at": refresh_obtained,
        "updated_at": _iso(now),
    }


def save_token(token: dict[str, Any], path: Path) -> None:
    ensure_outside_repo(path, "token")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(token, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def load_token(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def run_authorization(
    client: dict[str, Any],
    token_path: Path,
    *,
    scopes: tuple[str, ...] = DEFAULT_SCOPES,
    timeout: float = 300.0,
    open_browser: Callable[[str], Any] | None = webbrowser.open,
    transport: HttpTransport = urllib_transport,
    announce: Callable[[str], None] = print,
    now: Callable[[], float] = _now,
) -> dict[str, Any]:
    """ブラウザで本人が同意 → loopback で code を受け → token を repo 外へ保存する。"""
    ensure_outside_repo(token_path, "token")
    verifier, challenge = make_pkce_pair()
    state = secrets.token_urlsafe(24)
    with LoopbackReceiver() as receiver:
        url = build_authorization_url(
            client, redirect_uri=receiver.redirect_uri, state=state, code_challenge=challenge, scopes=scopes
        )
        announce(f"ブラウザで Google の同意画面を開きます。開かない場合はこの URL を開いてください:\n{url}")
        if open_browser is not None:
            open_browser(url)
        params = receiver.wait(timeout)
    if params.get("error"):
        raise OAuthError(f"authorization denied: {params['error']}")
    if not secrets.compare_digest(params.get("state", ""), state):
        raise OAuthError("state mismatch in authorization response")
    payload = _token_request(
        client,
        {
            "grant_type": "authorization_code",
            "code": params["code"],
            "client_id": client["client_id"],
            "redirect_uri": receiver.redirect_uri,
            "code_verifier": verifier,
        },
        transport,
    )
    token = _token_record(client, payload, now(), None)
    if not token.get("refresh_token"):
        raise OAuthError("no refresh_token returned; revoke the app grant and authorize again")
    save_token(token, token_path)
    return token


def get_access_token(
    client: dict[str, Any],
    token_path: Path,
    *,
    transport: HttpTransport = urllib_transport,
    now: Callable[[], float] = _now,
) -> str:
    """保存済み token から有効な access token を返す。期限が近ければ refresh して保存し直す。"""
    token = load_token(token_path)
    if not token:
        raise OAuthError(f"no token at {token_path}; run youtube-auth first")
    if token.get("client_id") != client["client_id"]:
        raise OAuthError("token was issued for a different OAuth client; run youtube-auth again")
    expires = datetime.fromisoformat(token["expires_at"]).timestamp()
    if expires - now() > REFRESH_MARGIN_SECONDS:
        return token["access_token"]
    if not token.get("refresh_token"):
        raise OAuthError("access token expired and no refresh_token; run youtube-auth again")
    try:
        payload = _token_request(
            client,
            {"grant_type": "refresh_token", "refresh_token": token["refresh_token"], "client_id": client["client_id"]},
            transport,
        )
    except OAuthError as exc:
        if "invalid_grant" in str(exc):
            raise OAuthError(
                "refresh token was rejected (invalid_grant). If the consent screen is in Testing, "
                "refresh tokens expire after 7 days; run youtube-auth again"
            ) from exc
        raise
    refreshed = _token_record(client, payload, now(), token)
    save_token(refreshed, token_path)
    return refreshed["access_token"]


def token_status(token_path: Path, *, now: Callable[[], float] = _now) -> dict[str, Any]:
    """token の有無・期限・refresh token の経過日数を返す（値は表示しない）。"""
    token = load_token(token_path)
    if not token:
        return {"token_path": str(token_path), "exists": False}
    t = now()
    expires = datetime.fromisoformat(token["expires_at"]).timestamp()
    obtained = token.get("refresh_token_obtained_at")
    age_days = None
    if obtained:
        age_days = round((t - datetime.fromisoformat(obtained).timestamp()) / 86400, 2)
    warnings = []
    if not token.get("refresh_token"):
        warnings.append("no refresh_token stored")
    if age_days is not None and age_days >= TESTING_REFRESH_TOKEN_DAYS - 1:
        warnings.append(
            f"refresh token is {age_days} days old; in Testing publishing status it expires after "
            f"{TESTING_REFRESH_TOKEN_DAYS} days"
        )
    return {
        "token_path": str(token_path),
        "exists": True,
        "client_id": token.get("client_id"),
        "scope": token.get("scope"),
        "access_token_expires_at": token.get("expires_at"),
        "access_token_valid": expires - t > REFRESH_MARGIN_SECONDS,
        "has_refresh_token": bool(token.get("refresh_token")),
        "refresh_token_obtained_at": obtained,
        "refresh_token_age_days": age_days,
        "warnings": warnings,
    }
