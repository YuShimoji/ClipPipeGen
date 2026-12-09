"""INT-01: desktop OAuth（loopback＋PKCE）を fake token endpoint で検証する。実 Google には接続しない。"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

from src.cli import main as cli_main
from src.integrations.youtube import oauth
from src.integrations.youtube.transport import HttpResponse

CLIENT = {
    "client_id": "cid.apps.googleusercontent.com",
    "client_secret": "desktop-secret",
    "auth_uri": oauth.AUTH_URI,
    "token_uri": oauth.TOKEN_URI,
}


class FakeTokenEndpoint:
    def __init__(self, responses: list[tuple[int, dict]]):
        self.responses = list(responses)
        self.requests: list[dict[str, str]] = []

    def __call__(self, method, url, *, headers=None, body=None, timeout=60.0):
        assert method == "POST" and url == oauth.TOKEN_URI
        form = {k: v[0] for k, v in urllib.parse.parse_qs(body.decode("ascii")).items()}
        self.requests.append(form)
        status, payload = self.responses.pop(0)
        return HttpResponse(status, {}, json.dumps(payload).encode("utf-8"))


def _browser(state_override: str | None = None):
    """Google の同意後のリダイレクトを再現: 認可 URL の redirect_uri へ code と state を付けて GET する。"""
    seen: dict[str, str] = {}

    def open_browser(url: str) -> None:
        q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}
        seen.update(q)
        target = q["redirect_uri"] + "/?" + urllib.parse.urlencode(
            {"code": "auth-code-1", "state": state_override or q["state"]}
        )
        threading.Thread(target=lambda: urllib.request.urlopen(target, timeout=5).read(), daemon=True).start()

    return open_browser, seen


def test_authorization_url_uses_pkce_s256_and_loopback():
    verifier, challenge = oauth.make_pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected
    url = oauth.build_authorization_url(CLIENT, redirect_uri="http://127.0.0.1:5555", state="s", code_challenge=challenge)
    q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(url).query).items()}
    assert q["code_challenge_method"] == "S256"
    assert q["redirect_uri"].startswith("http://127.0.0.1:")
    assert q["scope"] == "https://www.googleapis.com/auth/youtube.upload"
    assert q["access_type"] == "offline"


def test_run_authorization_exchanges_code_with_verifier_and_saves_token(tmp_path: Path):
    endpoint = FakeTokenEndpoint([(200, {"access_token": "at1", "refresh_token": "rt1", "expires_in": 3600, "scope": "s"})])
    open_browser, seen = _browser()
    token_path = tmp_path / "tok" / "token.json"
    token = oauth.run_authorization(
        CLIENT, token_path, open_browser=open_browser, transport=endpoint, timeout=10, announce=lambda _m: None
    )
    req = endpoint.requests[0]
    assert req["grant_type"] == "authorization_code" and req["code"] == "auth-code-1"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(req["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    assert challenge == seen["code_challenge"]
    assert req["redirect_uri"] == seen["redirect_uri"]
    saved = json.loads(token_path.read_text(encoding="utf-8"))
    assert saved["refresh_token"] == "rt1" and token["access_token"] == "at1"


def test_state_mismatch_is_rejected(tmp_path: Path):
    endpoint = FakeTokenEndpoint([])
    open_browser, _ = _browser(state_override="forged")
    with pytest.raises(oauth.OAuthError, match="state mismatch"):
        oauth.run_authorization(
            CLIENT, tmp_path / "t.json", open_browser=open_browser, transport=endpoint, timeout=10, announce=lambda _m: None
        )
    assert endpoint.requests == []


def test_token_inside_repo_is_refused():
    with pytest.raises(oauth.OAuthError, match="outside the repository"):
        oauth.save_token({"access_token": "x"}, oauth.REPO_ROOT / "token.json")


def test_web_client_type_is_refused(tmp_path: Path):
    p = tmp_path / "client.json"
    p.write_text(json.dumps({"web": {"client_id": "x"}}), encoding="utf-8")
    with pytest.raises(oauth.OAuthError, match="Desktop app"):
        oauth.load_client_config(p)


def _saved_token(tmp_path: Path, *, expires_in: float, now: float) -> Path:
    path = tmp_path / "token.json"
    record = oauth._token_record(CLIENT, {"access_token": "old", "refresh_token": "rt", "expires_in": expires_in}, now, None)
    oauth.save_token(record, path)
    return path


def test_get_access_token_refreshes_near_expiry_and_keeps_refresh_token(tmp_path: Path):
    path = _saved_token(tmp_path, expires_in=60, now=1_000_000)
    endpoint = FakeTokenEndpoint([(200, {"access_token": "new", "expires_in": 3600})])
    assert oauth.get_access_token(CLIENT, path, transport=endpoint, now=lambda: 1_000_000) == "new"
    assert endpoint.requests[0]["grant_type"] == "refresh_token"
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["refresh_token"] == "rt" and saved["access_token"] == "new"


def test_valid_token_is_reused_without_network(tmp_path: Path):
    path = _saved_token(tmp_path, expires_in=3600, now=1_000_000)
    endpoint = FakeTokenEndpoint([])
    assert oauth.get_access_token(CLIENT, path, transport=endpoint, now=lambda: 1_000_000) == "old"


def test_invalid_grant_explains_testing_expiry(tmp_path: Path):
    path = _saved_token(tmp_path, expires_in=0, now=1_000_000)
    endpoint = FakeTokenEndpoint([(400, {"error": "invalid_grant", "error_description": "Token has been expired or revoked."})])
    with pytest.raises(oauth.OAuthError, match="7 days"):
        oauth.get_access_token(CLIENT, path, transport=endpoint, now=lambda: 1_000_000)


def test_token_status_warns_before_testing_expiry(tmp_path: Path):
    path = _saved_token(tmp_path, expires_in=3600, now=1_000_000)
    status = oauth.token_status(path, now=lambda: 1_000_000 + 6.5 * 86400)
    assert status["has_refresh_token"] is True
    assert status["access_token_valid"] is False
    assert any("7 days" in w for w in status["warnings"])
    assert "access_token" not in json.dumps(status).replace("access_token_", "")


def test_cli_status_without_token(tmp_path: Path, capsys):
    assert cli_main.main(["youtube-auth", "--status", "--token", str(tmp_path / "none.json")]) == 0
    assert json.loads(capsys.readouterr().out)["exists"] is False
