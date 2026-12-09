"""PB-02〜04: fake YouTube で resumable upload・再開・thumbnails.set・receipt・rights 照合を検証する。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.cli import main as cli_main
from src.integrations.youtube import upload as up
from src.integrations.youtube.transport import HttpResponse, TransportError
from src.pipeline import publish_draft as pd
from src.pipeline.publish_rights_gate import check_rights_acceptance
from src.pipeline.rights_manifest import set_compliance_status

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_RIGHTS = REPO_ROOT / "samples" / "episode_example" / "rights_manifest.json"
SESSION = "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=FAKE"
MEDIA = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40


class FakeYouTube:
    """resumable upload と thumbnails.set を真似る。drop_after を指定すると最初の PUT をその位置で切断する。"""

    def __init__(self, *, drop_after: int | None = None, thumb_status: int = 200, privacy_returned: str | None = None):
        self.drop_after = drop_after
        self.thumb_status = thumb_status
        self.privacy_returned = privacy_returned
        self.received = b""
        self.calls: list[tuple[str, str, dict]] = []
        self.init_body: dict | None = None
        self.thumbnail_bytes: bytes | None = None

    def __call__(self, method, url, *, headers=None, body=None, timeout=60.0):
        headers = headers or {}
        self.calls.append((method, url, dict(headers)))
        assert headers.get("Authorization") == "Bearer at-1"
        if method == "POST" and url == up.UPLOAD_INIT_URL:
            self.init_body = json.loads(body.decode("utf-8"))
            self.total = int(headers["X-Upload-Content-Length"])
            return HttpResponse(200, {"Location": SESSION})
        if method == "PUT" and url == SESSION:
            cr = headers.get("Content-Range", "")
            if cr.startswith("bytes */"):
                if len(self.received) == self.total:
                    return self._done()
                hdr = {"Range": f"bytes=0-{len(self.received) - 1}"} if self.received else {}
                return HttpResponse(308, hdr)
            data = body.read() if hasattr(body, "read") else body
            if cr:
                start = int(cr.split(" ")[1].split("-")[0])
                assert start == len(self.received), "resume must start after the last received byte"
            assert int(headers["Content-Length"]) == len(data)
            if self.drop_after is not None:
                self.received += data[: self.drop_after]
                self.drop_after = None
                raise TransportError("connection reset")
            self.received += data
            return self._done()
        if method == "POST" and url.startswith("https://www.googleapis.com/upload/youtube/v3/thumbnails/set"):
            assert url.endswith("videoId=VID123")
            self.thumbnail_bytes = body
            return HttpResponse(self.thumb_status, {}, b"{}" if self.thumb_status == 200 else b'{"error":{"message":"forbidden"}}')
        raise AssertionError(f"unexpected call {method} {url}")

    def _done(self):
        privacy = self.privacy_returned or self.init_body["status"]["privacyStatus"]
        video = {"id": "VID123", "status": {"privacyStatus": privacy, "uploadStatus": "uploaded"}}
        return HttpResponse(201, {}, json.dumps(video).encode("utf-8"))


@pytest.fixture()
def draft_path(tmp_path: Path) -> Path:
    ep = tmp_path / "ep"
    ep.mkdir()
    rights = json.loads(SAMPLE_RIGHTS.read_text(encoding="utf-8"))
    rights = set_compliance_status(rights, status="passed", checked_by="user:tester")
    (ep / "rights_manifest.json").write_text(json.dumps(rights, ensure_ascii=False), encoding="utf-8")
    (ep / "final.mp4").write_bytes(MEDIA)
    (ep / "thumb.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x05" * 512)
    draft = pd.build_publish_draft(
        episode_dir=ep, media_path=ep / "final.mp4", thumbnail_path=ep / "thumb.png",
        title="t", description="d", made_for_kids=False, contains_synthetic_media=False,
    )
    path = ep / "publish_draft.json"
    pd.save_publish_draft(draft, path)
    return path


def _verifier_for(
    draft_path: Path, *, state="current", kind="rights_acceptance", verdict="accept",
    scope="private_upload", sha=None, role="publish_draft",
):
    """SH-11 verify_decision と同じ形の返り値を返す fake。"""
    calls = []

    def verify(*, receipt_path, base_dir=None):
        calls.append((receipt_path, base_dir))
        recorded = sha or pd.sha256_file(draft_path)
        current = pd.sha256_file(draft_path)
        return {
            "state": state, "reason": None, "kind": kind, "verdict": verdict, "reviewer": "user:tester",
            "scope": scope,
            "subjects": [{
                "role": role, "path": str(draft_path), "recorded_sha256": recorded,
                "current_sha256": current, "exists": True, "match": recorded == current,
            }],
        }

    verify.calls = calls  # type: ignore[attr-defined]
    return verify


def _upload(draft_path: Path, yt: FakeYouTube, **kw):
    return up.run_upload(
        draft_path,
        decision_path=draft_path.parent / "decision.json",
        access_token_provider=lambda: "at-1",
        verifier=kw.pop("verifier", _verifier_for(draft_path)),
        transport=yt,
        sleep=lambda _s: None,
        **kw,
    )


def test_private_upload_sets_thumbnail_and_writes_receipt(draft_path: Path):
    yt = FakeYouTube()
    record = _upload(draft_path, yt)
    assert yt.received == MEDIA
    assert yt.init_body["status"]["privacyStatus"] == "private"
    assert yt.init_body["status"]["selfDeclaredMadeForKids"] is False
    assert yt.thumbnail_bytes.startswith(b"\x89PNG")
    receipt = json.loads((draft_path.parent / "upload_receipt.json").read_text(encoding="utf-8"))
    assert receipt == record
    assert receipt["state"] == "uploaded"
    assert receipt["video"]["id"] == "VID123" and receipt["video"]["privacyStatus"] == "private"
    assert receipt["thumbnail_result"]["status"] == "set"
    assert receipt["publish_draft"]["sha256"] == pd.sha256_file(draft_path)
    assert receipt["rights_acceptance"]["ok"] is True
    assert "at-1" not in json.dumps(receipt)


def test_interrupted_upload_resumes_from_reported_range(draft_path: Path):
    yt = FakeYouTube(drop_after=3000)
    record = _upload(draft_path, yt)
    assert yt.received == MEDIA
    actions = [a["action"] for a in record["attempts"]]
    assert actions[:4] == ["start_session", "put_media", "query_offset", "put_media"]
    assert record["attempts"][2]["offset"] == 3000


@pytest.mark.parametrize(
    "kw, reason",
    [
        ({"state": "stale"}, "not current"),
        ({"kind": "render"}, "kind"),
        ({"verdict": "reject"}, "needs accept"),
        ({"sha": "0" * 64}, "different publish_draft"),
        ({"role": "rights_manifest"}, "does not bind a publish_draft"),
        ({"scope": "none"}, "does not cover"),
    ],
)
def test_rights_acceptance_must_be_current_accept_for_this_draft(draft_path: Path, kw, reason):
    yt = FakeYouTube()
    with pytest.raises(up.UploadError, match=reason):
        _upload(draft_path, yt, verifier=_verifier_for(draft_path, **kw))
    assert yt.calls == []  # nothing sent
    assert not (draft_path.parent / "upload_receipt.json").exists()


def test_missing_verifier_module_blocks_upload(draft_path: Path, monkeypatch):
    import src.pipeline.publish_rights_gate as gate

    monkeypatch.setattr(gate, "_load_default_verifier", lambda: None)
    result = check_rights_acceptance(draft_path.parent / "d.json", publish_draft_sha256="x")
    assert result["ok"] is False and result["state"] == "verifier_unavailable"
    assert check_rights_acceptance(None, publish_draft_sha256="x")["ok"] is False


def test_rights_values_alone_do_not_block_when_acceptance_is_current(draft_path: Path):
    """compliance_check=pending / permitted=false でも、本人の acceptance が current なら送れる（値で止めない）。"""
    rights_path = draft_path.parent / "rights_manifest.json"
    rights = json.loads(rights_path.read_text(encoding="utf-8"))
    rights["third_party_ip"] = [{"kind": "music", "name": "BGM", "rights_holder": "x", "permitted": False}]
    rights["compliance_check"]["status"] = "pending"
    rights_path.write_text(json.dumps(rights, ensure_ascii=False), encoding="utf-8")
    draft = pd.build_publish_draft(
        episode_dir=draft_path.parent, media_path=draft_path.parent / "final.mp4",
        title="t", description="d", made_for_kids=False, contains_synthetic_media=False,
    )
    pd.save_publish_draft(draft, draft_path)
    record = _upload(draft_path, FakeYouTube())
    assert record["state"] == "uploaded"
    assert record["thumbnail_result"]["status"] == "skipped"


def test_changed_media_blocks_before_sending(draft_path: Path):
    (draft_path.parent / "final.mp4").write_bytes(b"different")
    yt = FakeYouTube()
    with pytest.raises(up.UploadError, match="validation errors"):
        _upload(draft_path, yt)
    assert yt.calls == []


def test_second_upload_is_refused_then_allowed_with_archive(draft_path: Path):
    _upload(draft_path, FakeYouTube())
    with pytest.raises(up.UploadError, match="already uploaded"):
        _upload(draft_path, FakeYouTube())
    record = _upload(draft_path, FakeYouTube(), allow_reupload=True)
    assert record["previous_receipt"].endswith("upload_receipt.1.json")
    assert (draft_path.parent / "upload_receipt.1.json").is_file()


def test_thumbnail_failure_keeps_upload_and_can_be_retried(draft_path: Path):
    record = _upload(draft_path, FakeYouTube(thumb_status=403))
    assert record["state"] == "uploaded_thumbnail_failed"
    assert record["video"]["id"] == "VID123"
    retried = up.retry_thumbnail(
        draft_path.parent / "upload_receipt.json", access_token_provider=lambda: "at-1", transport=FakeYouTube()
    )
    assert retried["state"] == "uploaded" and retried["thumbnail_result"]["status"] == "set"


def test_upload_failure_writes_failed_receipt(draft_path: Path):
    class Rejecting(FakeYouTube):
        def __call__(self, method, url, **kw):
            if method == "POST" and url == up.UPLOAD_INIT_URL:
                return HttpResponse(403, {}, b'{"error":{"message":"quota","errors":[{"reason":"quotaExceeded"}]}}')
            return super().__call__(method, url, **kw)

    with pytest.raises(up.UploadError, match="receipt written"):
        _upload(draft_path, Rejecting())
    receipt = json.loads((draft_path.parent / "upload_receipt.json").read_text(encoding="utf-8"))
    assert receipt["state"] == "upload_failed" and "quotaExceeded" in receipt["error"]
    # a failed attempt does not count as uploaded
    _upload(draft_path, FakeYouTube())


def test_privacy_mismatch_is_recorded(draft_path: Path):
    record = _upload(draft_path, FakeYouTube(privacy_returned="public"))
    assert record["privacy_mismatch"] == {"requested": "private", "returned": "public"}


def test_cli_dry_run_reports_blockers_without_network(draft_path: Path, capsys):
    rc = cli_main.main(["upload-youtube", "--publish-draft", str(draft_path), "--dry-run"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 1 and out["ready"] is False
    assert any("rights acceptance" in b for b in out["blockers"])
    assert out["privacy_status"] == "private"
    assert out["quota"]["thumbnails_set_units"] == 50


def test_urllib_transport_streams_file_put_and_returns_308_without_following(tmp_path: Path):
    """実 transport: 308（Range 付き）を redirect として追わず応答として返し、file body を Content-Length どおり送る。"""
    import http.server
    import threading

    from src.integrations.youtube.transport import urllib_transport

    got: dict = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_PUT(self):  # noqa: N802
            n = int(self.headers["Content-Length"])
            got["body"] = self.rfile.read(n)
            got["range"] = self.headers.get("Content-Range")
            if got["range"] and got["range"].startswith("bytes */"):
                self.send_response(308)
                self.send_header("Range", "bytes=0-9")
                self.send_header("Location", "http://127.0.0.1:1/should-not-follow")
                self.end_headers()
                return
            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"id":"V"}')

        def log_message(self, *a):
            return

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/up"
    try:
        f = tmp_path / "m.bin"
        f.write_bytes(MEDIA)
        with f.open("rb") as fh:
            fh.seek(10)
            resp = urllib_transport("PUT", url, headers={"Content-Length": str(len(MEDIA) - 10)}, body=fh)
        assert resp.status == 201 and got["body"] == MEDIA[10:]
        resp = urllib_transport("PUT", url, headers={"Content-Length": "0", "Content-Range": f"bytes */{len(MEDIA)}"}, body=b"")
        assert resp.status == 308 and resp.header("Range") == "bytes=0-9"
    finally:
        srv.shutdown()
        srv.server_close()


# --------------------------------------------------------------------------- CR-02 × SH-11 結合（実 record/verify）


def _record_acceptance(draft_path: Path, base: Path, *, verdict="accept", scope="private_upload", name="acc.json"):
    from src.pipeline.decision_receipt import record_decision

    ep = draft_path.parent
    out = ep / "decisions" / name
    record_decision(
        kind="rights_acceptance",
        decision={"verdict": verdict, "reviewer": "user:tester", "reviewed_at": "2026-12-09T10:00:00+09:00", "scope": scope},
        subjects=[("rights_manifest", ep / "rights_manifest.json"), ("publish_draft", draft_path)],
        output_path=out,
        base_dir=base,
    )
    return out


def _real_upload(draft_path: Path, decision: Path, base: Path, yt: FakeYouTube, **kw):
    return up.run_upload(
        draft_path, decision_path=decision, access_token_provider=lambda: "at-1",
        transport=yt, sleep=lambda _s: None, decision_base_dir=base, **kw,
    )


def test_real_decision_receipt_allows_upload(draft_path: Path, tmp_path: Path):
    decision = _record_acceptance(draft_path, tmp_path)
    record = _real_upload(draft_path, decision, tmp_path, FakeYouTube())
    assert record["state"] == "uploaded"
    gate = record["rights_acceptance"]
    assert gate["ok"] is True and gate["state"] == "current" and gate["scope"] == "private_upload"
    assert gate["publish_draft_subject"]["recorded_sha256"] == pd.sha256_file(draft_path)


def test_real_decision_goes_stale_when_draft_changes(draft_path: Path, tmp_path: Path):
    decision = _record_acceptance(draft_path, tmp_path)
    draft = json.loads(draft_path.read_text(encoding="utf-8"))
    draft["snippet"]["title"] = "changed after acceptance"
    pd.save_publish_draft(draft, draft_path)
    yt = FakeYouTube()
    with pytest.raises(up.UploadError, match="not current"):
        _real_upload(draft_path, decision, tmp_path, yt)
    assert yt.calls == []


def test_real_reject_verdict_blocks_upload(draft_path: Path, tmp_path: Path):
    decision = _record_acceptance(draft_path, tmp_path, verdict="reject")
    with pytest.raises(up.UploadError, match="needs accept"):
        _real_upload(draft_path, decision, tmp_path, FakeYouTube())


def test_real_private_scope_does_not_cover_unlisted(draft_path: Path, tmp_path: Path):
    draft = json.loads(draft_path.read_text(encoding="utf-8"))
    draft["status"]["privacyStatus"] = "unlisted"
    pd.save_publish_draft(draft, draft_path)
    narrow = _record_acceptance(draft_path, tmp_path, scope="private_upload", name="narrow.json")
    pre = up.build_preflight(
        draft_path, decision_path=narrow, receipt_path=draft_path.parent / "r.json", decision_base_dir=tmp_path
    )
    assert pre["ready"] is False and "does not cover" in pre["rights_acceptance"]["reason"]
    wide = _record_acceptance(draft_path, tmp_path, scope="unlisted_upload", name="wide.json")
    pre = up.build_preflight(
        draft_path, decision_path=wide, receipt_path=draft_path.parent / "r.json", decision_base_dir=tmp_path
    )
    assert pre["ready"] is True


def test_rights_acceptance_requires_publish_draft_subject(draft_path: Path, tmp_path: Path):
    from src.pipeline.decision_receipt import DecisionError, record_decision

    with pytest.raises(DecisionError):
        record_decision(
            kind="rights_acceptance",
            decision={"verdict": "accept", "reviewer": "user:t", "reviewed_at": "2026-12-09T10:00:00+09:00", "scope": "private_upload"},
            subjects=[("rights_manifest", draft_path.parent / "rights_manifest.json")],
            output_path=draft_path.parent / "decisions" / "x.json",
            base_dir=tmp_path,
        )


def test_wrong_decision_base_dir_does_not_pass(draft_path: Path, tmp_path: Path):
    decision = _record_acceptance(draft_path, tmp_path)
    pre = up.build_preflight(
        draft_path, decision_path=decision, receipt_path=draft_path.parent / "r.json",
        decision_base_dir=draft_path.parent / "elsewhere",
    )
    assert pre["ready"] is False


# --------------------------------------------------------------------------- OUT-15 receipt / TH-02 export 契約


def _production_package(root: Path, data: bytes = MEDIA) -> Path:
    pkg = root / "render"
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "final_video.mp4").write_bytes(data)
    (pkg / "production_render_receipt.json").write_text(json.dumps({
        "schema_version": pd.PRODUCTION_RENDER_RECEIPT_SCHEMA,
        "feature_id": "OUT-15",
        "artifact": {"path": "final_video.mp4", "sha256": pd.sha256_file(pkg / "final_video.mp4")},
    }), encoding="utf-8")
    return pkg


def _thumbnail_export(ep: Path, *, errors=(), findings=()) -> Path:
    img = ep / "thumbnail.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0" + b"\x07" * 600)
    path = ep / "thumbnail_export.json"
    path.write_text(json.dumps({
        "output_image": {"path": str(img), "format": "jpeg", "width": 1280, "height": 720,
                          "size_bytes": img.stat().st_size, "sha256": pd.sha256_file(img)},
        "findings": list(findings), "errors": list(errors),
    }), encoding="utf-8")
    return path


def _draft_from_contracts(ep: Path, pkg: Path, export: Path) -> dict:
    media, render_ref = pd.media_from_production_render(pkg)
    thumb, export_ref = pd.thumbnail_from_export(export)
    return pd.build_publish_draft(
        episode_dir=ep, media_path=media, thumbnail_path=thumb, production_render=render_ref,
        thumbnail_export=export_ref, title="t", description="d", made_for_kids=False,
        contains_synthetic_media=False,
    )


def test_draft_binds_production_render_receipt_and_thumbnail_export(draft_path: Path):
    ep = draft_path.parent
    pkg = _production_package(ep)
    draft = _draft_from_contracts(ep, pkg, _thumbnail_export(ep))
    assert draft["media"]["sha256"] == pd.sha256_file(pkg / "final_video.mp4")
    assert draft["media"]["production_render"]["feature_id"] == "OUT-15"
    assert draft["thumbnail"]["thumbnail_export"]["sha256"] == pd.sha256_file(ep / "thumbnail_export.json")
    assert not [i for i in pd.validate_publish_draft(draft, draft_dir=ep) if i.severity == "error"]
    # receipt が書き換わったら draft の検証で止まる
    receipt = pkg / "production_render_receipt.json"
    receipt.write_text(receipt.read_text(encoding="utf-8") + " ", encoding="utf-8")
    codes = {i.code for i in pd.validate_publish_draft(draft, draft_dir=ep)}
    assert "PRODUCTION_RENDER_RECEIPT_CHANGED" in codes


def test_production_render_video_must_match_receipt(draft_path: Path):
    pkg = _production_package(draft_path.parent)
    (pkg / "final_video.mp4").write_bytes(b"re-encoded")
    with pytest.raises(pd.PublishDraftError, match="does not match its receipt"):
        pd.media_from_production_render(pkg)


@pytest.mark.parametrize(
    "kw, match",
    [
        ({"errors": ["OUTPUT_FAILS_YOUTUBE_REQUIREMENTS"]}, "has errors"),
        ({"findings": [{"code": "SIZE_TOO_LARGE", "severity": "error"}]}, "error findings"),
    ],
)
def test_thumbnail_export_contract_rejects_errors(draft_path: Path, kw, match):
    export = _thumbnail_export(draft_path.parent, **kw)
    with pytest.raises(pd.PublishDraftError, match=match):
        pd.thumbnail_from_export(export)


def test_thumbnail_export_warning_findings_are_allowed(draft_path: Path):
    export = _thumbnail_export(draft_path.parent, findings=[{"code": "NOT_1280x720", "severity": "warning"}])
    image, ref = pd.thumbnail_from_export(export)
    assert image.name == "thumbnail.jpg" and ref["export_sha256"] == pd.sha256_file(export)


def test_thumbnail_changed_during_upload_is_not_sent(draft_path: Path):
    thumb = draft_path.parent / "thumb.png"

    class SwapDuringUpload(FakeYouTube):
        def _done(self):
            thumb.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x09" * 512)  # 送信中に差し替わった
            return super()._done()

    yt = SwapDuringUpload()
    record = _upload(draft_path, yt)
    assert record["state"] == "uploaded_thumbnail_failed"
    assert "changed since the upload preflight" in record["thumbnail_result"]["error"]
    assert yt.thumbnail_bytes is None


def test_production_acceptance_is_readback_not_blocker(draft_path: Path, tmp_path: Path):
    ep = draft_path.parent
    pkg = _production_package(ep)
    draft = _draft_from_contracts(ep, pkg, _thumbnail_export(ep))
    pd.save_publish_draft(draft, draft_path)
    decision = _record_acceptance(draft_path, tmp_path)
    pre = up.build_preflight(
        draft_path, decision_path=decision, receipt_path=ep / "r.json", decision_base_dir=tmp_path
    )
    assert pre["ready"] is True
    assert pre["production_render_acceptance"]["state"] == "pending"
    assert any("production render acceptance is pending" in w for w in pre["warnings"])
