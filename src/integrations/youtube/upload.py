"""PB-02 resumable upload / PB-03 thumbnails.set / PB-04 upload_receipt.

一次情報（2026-12-09 確認）:
- https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol
- https://developers.google.com/youtube/v3/docs/videos/insert （quota: 1 call、Video Uploads バケット既定 100/日）
- https://developers.google.com/youtube/v3/docs/thumbnails/set （50 units）

v1 は private / unlisted だけを送る。public 化・visibility 変更（OUT-03）は扱わない。
token・access token は receipt に書かない。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from src.pipeline.publish_draft import (
    load_publish_draft,
    resolve_draft_path,
    validate_publish_draft,
)
from src.pipeline.publish_rights_gate import DecisionVerifier, check_rights_acceptance

from .transport import HttpResponse, HttpTransport, TransportError, urllib_transport

UPLOAD_INIT_URL = (
    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
)
THUMBNAIL_SET_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={video_id}"
RETRYABLE_STATUS = frozenset({500, 502, 503, 504})
RECEIPT_SCHEMA_VERSION = "v1"
RECEIPT_KIND = "clippipegen.upload_receipt"
UPLOADED_STATES = frozenset({"uploaded", "uploaded_thumbnail_failed"})
_RANGE_RE = re.compile(r"bytes=0-(\d+)")


class UploadError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _error_text(resp: HttpResponse) -> str:
    try:
        data = json.loads(resp.body.decode("utf-8"))
        err = data.get("error", {})
        reasons = [e.get("reason") for e in err.get("errors", []) if isinstance(e, dict)]
        return f"{err.get('message', '')} {reasons}".strip()
    except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        return resp.body[:300].decode("utf-8", "replace")


def video_resource(draft: dict[str, Any]) -> dict[str, Any]:
    """publish_draft から videos.insert の body（snippet・status）を作る。"""
    snippet = {k: v for k, v in draft["snippet"].items() if v not in (None, "", [])}
    snippet.setdefault("title", draft["snippet"]["title"])
    status = dict(draft["status"])
    return {"snippet": snippet, "status": status}


def start_session(
    access_token: str, resource: dict[str, Any], size: int, mime: str, transport: HttpTransport
) -> str:
    body = json.dumps(resource, ensure_ascii=False).encode("utf-8")
    resp = transport(
        "POST",
        UPLOAD_INIT_URL,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json; charset=UTF-8",
            "Content-Length": str(len(body)),
            "X-Upload-Content-Length": str(size),
            "X-Upload-Content-Type": mime,
        },
        body=body,
    )
    location = resp.header("Location")
    if resp.status != 200 or not location:
        raise UploadError(f"upload session was not created: http {resp.status} {_error_text(resp)}", status=resp.status)
    return location


def query_offset(session_uri: str, size: int, access_token: str, transport: HttpTransport) -> tuple[int, dict | None]:
    """中断後に受信済みバイト数を聞く。完了していれば (size, video) を返す。"""
    resp = transport(
        "PUT",
        session_uri,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Length": "0",
            "Content-Range": f"bytes */{size}",
        },
        body=b"",
    )
    if resp.status in (200, 201):
        return size, json.loads(resp.body.decode("utf-8"))
    if resp.status == 308:
        m = _RANGE_RE.search(resp.header("Range") or "")
        return (int(m.group(1)) + 1 if m else 0), None
    if resp.status == 404:
        raise UploadError("upload session expired (404); start a new upload", status=404)
    if resp.status in RETRYABLE_STATUS:
        raise TransportError(f"status query got http {resp.status}")
    raise UploadError(f"status query failed: http {resp.status} {_error_text(resp)}", status=resp.status)


def upload_media(
    session_uri: str,
    path: Path,
    size: int,
    mime: str,
    access_token: str,
    transport: HttpTransport,
    *,
    sleep: Callable[[float], None] = time.sleep,
    max_retries: int = 6,
    attempts: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """本体を PUT し、切断・5xx のときは受信済み位置から再開する。"""
    log = attempts if attempts is not None else []
    offset = 0
    retries = 0
    while True:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": mime,
            "Content-Length": str(size - offset),
        }
        if offset:
            headers["Content-Range"] = f"bytes {offset}-{size - 1}/{size}"
        resp: HttpResponse | None = None
        try:
            with path.open("rb") as f:
                f.seek(offset)
                resp = transport("PUT", session_uri, headers=headers, body=f, timeout=600.0)
        except TransportError as exc:
            log.append({"action": "put_media", "offset": offset, "result": f"transport_error: {exc}", "at": _iso_now()})
        if resp is not None:
            log.append({"action": "put_media", "offset": offset, "result": resp.status, "at": _iso_now()})
            if resp.status in (200, 201):
                return json.loads(resp.body.decode("utf-8"))
            if resp.status == 404:
                raise UploadError("upload session expired (404); start a new upload", status=404)
            if resp.status not in RETRYABLE_STATUS and resp.status != 308:
                raise UploadError(f"upload rejected: http {resp.status} {_error_text(resp)}", status=resp.status)
        retries += 1
        if retries > max_retries:
            raise UploadError(f"upload did not complete after {max_retries} retries")
        sleep(min(2 ** retries, 64))
        try:
            offset, done = query_offset(session_uri, size, access_token, transport)
        except TransportError as exc:
            log.append({"action": "query_offset", "result": f"transport_error: {exc}", "at": _iso_now()})
            continue
        log.append({"action": "query_offset", "offset": offset, "at": _iso_now()})
        if done is not None:
            return done


def set_thumbnail(
    video_id: str, path: Path, mime: str, access_token: str, transport: HttpTransport
) -> dict[str, Any]:
    data = path.read_bytes()
    try:
        resp = transport(
            "POST",
            THUMBNAIL_SET_URL.format(video_id=video_id),
            headers={
                "Authorization": f"Bearer {access_token}",
                "Content-Type": mime,
                "Content-Length": str(len(data)),
            },
            body=data,
        )
    except TransportError as exc:
        return {"status": "failed", "http_status": None, "error": f"transport_error: {exc}"}
    if resp.status == 200:
        return {"status": "set", "http_status": 200, "error": None}
    return {"status": "failed", "http_status": resp.status, "error": _error_text(resp)}


def _write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _archive_existing_receipt(receipt: Path) -> Path | None:
    """前回の receipt（別 video id を含みうる）を消さずに連番名へ退避する。"""
    if not receipt.exists():
        return None
    n = 1
    while True:
        target = receipt.with_name(f"{receipt.stem}.{n}{receipt.suffix}")
        if not target.exists():
            os.replace(receipt, target)
            return target
        n += 1


def default_receipt_path(draft_path: Path) -> Path:
    return draft_path.parent / "upload_receipt.json"


def _production_acceptance_readback(
    draft: dict[str, Any], draft_dir: Path, root: Path
) -> dict[str, Any] | None:
    """OUT-16 の人の受入状態を読むだけ（upload の可否には使わない）。"""
    ref = (draft.get("media") or {}).get("production_render")
    if not isinstance(ref, dict) or not ref.get("receipt_path"):
        return None
    package = resolve_draft_path(str(ref["receipt_path"]), draft_dir).parent
    try:
        from src.integrations.render.production_render import production_acceptance_status

        status = production_acceptance_status(package, root=root)
    except Exception as exc:  # readback の失敗は upload を止めない
        return {"state": "unreadable", "accepted": False, "error": f"{type(exc).__name__}: {exc}"}
    latest = status.get("latest_decision") or {}
    return {
        "state": status.get("state"),
        "accepted": bool(status.get("accepted")),
        "package_dir": status.get("package_dir"),
        "video_sha256": status.get("video_sha256"),
        "decision_count": status.get("decision_count"),
        "latest_reviewer": latest.get("reviewer"),
        "record_command": status.get("record_command"),
    }


def build_preflight(
    draft_path: Path,
    *,
    decision_path: Path | None,
    receipt_path: Path,
    verifier: DecisionVerifier | None = None,
    allow_reupload: bool = False,
    decision_base_dir: Path | None = None,
) -> dict[str, Any]:
    """通信せずに upload の可否と送る内容を返す（integration 実行 contract の preflight）。

    ``decision_base_dir`` は record-decision を実行したときの基準フォルダ（subject の相対パスの起点）。
    既定は現在のフォルダで、record-decision の既定と同じ。
    """
    draft = load_publish_draft(draft_path)
    draft_dir = draft_path.parent
    base_dir = Path(decision_base_dir) if decision_base_dir is not None else Path.cwd()
    draft_sha = _sha256_file(draft_path)
    issues = validate_publish_draft(draft, draft_dir=draft_dir)
    errors = [i.to_dict() for i in issues if i.severity == "error"]
    privacy = (draft.get("status") or {}).get("privacyStatus") or "private"
    rights_gate = check_rights_acceptance(
        decision_path,
        publish_draft_sha256=draft_sha,
        privacy_status=privacy,
        base_dir=base_dir,
        verifier=verifier,
    )
    warnings: list[str] = []
    render_acceptance = _production_acceptance_readback(draft, draft_dir, base_dir)
    if render_acceptance is not None and render_acceptance.get("state") != "accepted":
        warnings.append(f"production render acceptance is {render_acceptance.get('state')} (readback only)")
    blockers: list[str] = []
    if errors:
        blockers.append("publish_draft has validation errors")
    if not rights_gate["ok"]:
        blockers.append(f"rights acceptance: {rights_gate['reason']}")
    existing = None
    if receipt_path.is_file():
        existing = json.loads(receipt_path.read_text(encoding="utf-8"))
        if existing.get("state") in UPLOADED_STATES and not allow_reupload:
            blockers.append(
                f"already uploaded as video {existing.get('video', {}).get('id')}; "
                "use --allow-reupload to upload another copy"
            )
    media = draft.get("media") or {}
    thumb = draft.get("thumbnail")
    return {
        "action": "youtube_videos_insert",
        "ready": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "publish_draft": {"path": str(draft_path), "sha256": draft_sha},
        "episode_id": draft.get("episode_id"),
        "media": {
            "path": str(resolve_draft_path(media.get("path", ""), draft_dir)),
            "sha256": media.get("sha256"),
            "size_bytes": media.get("size_bytes"),
            "mime": media.get("mime"),
        },
        "thumbnail": None
        if not thumb
        else {"path": str(resolve_draft_path(thumb.get("path", ""), draft_dir)), "sha256": thumb.get("sha256")},
        "privacy_status": (draft.get("status") or {}).get("privacyStatus"),
        "title": (draft.get("snippet") or {}).get("title"),
        "rights_readback": draft.get("rights"),
        "rights_acceptance": rights_gate,
        "production_render_acceptance": render_acceptance,
        "validation_issues": [i.to_dict() for i in issues],
        "quota": {
            "videos_insert": "1 call from the Video Uploads bucket (default 100/day per project)",
            "thumbnails_set_units": 50 if thumb else 0,
        },
        "receipt_path": str(receipt_path),
        "existing_receipt_state": existing.get("state") if existing else None,
    }


def run_upload(
    draft_path: Path,
    *,
    decision_path: Path | None,
    access_token_provider: Callable[[], str],
    receipt_path: Path | None = None,
    verifier: DecisionVerifier | None = None,
    transport: HttpTransport = urllib_transport,
    sleep: Callable[[float], None] = time.sleep,
    allow_reupload: bool = False,
    skip_thumbnail: bool = False,
    decision_base_dir: Path | None = None,
) -> dict[str, Any]:
    """preflight → upload → thumbnails.set → upload_receipt.json。preflight が通らなければ送らない。"""
    draft_path = Path(draft_path)
    receipt = Path(receipt_path) if receipt_path else default_receipt_path(draft_path)
    pre = build_preflight(
        draft_path,
        decision_path=decision_path,
        receipt_path=receipt,
        verifier=verifier,
        allow_reupload=allow_reupload,
        decision_base_dir=decision_base_dir,
    )
    if not pre["ready"]:
        raise UploadError("preflight blocked: " + "; ".join(pre["blockers"]))

    draft = load_publish_draft(draft_path)
    media_path = Path(pre["media"]["path"])
    size = media_path.stat().st_size
    archived = _archive_existing_receipt(receipt)
    attempts: list[dict[str, Any]] = []
    record: dict[str, Any] = {
        "schema_version": RECEIPT_SCHEMA_VERSION,
        "kind": RECEIPT_KIND,
        "episode_id": draft.get("episode_id"),
        "state": "upload_failed",
        "started_at": _iso_now(),
        "finished_at": None,
        "publish_draft": pre["publish_draft"],
        "media": {"sha256": pre["media"]["sha256"], "size_bytes": size, "mime": pre["media"]["mime"]},
        "thumbnail_input": pre["thumbnail"],
        "rights_acceptance": pre["rights_acceptance"],
        "production_render_acceptance": pre["production_render_acceptance"],
        "warnings": pre["warnings"],
        "rights_readback": draft.get("rights"),
        "request": {
            "privacyStatus": draft["status"]["privacyStatus"],
            "title": draft["snippet"]["title"],
            "categoryId": draft["snippet"].get("categoryId"),
            "selfDeclaredMadeForKids": draft["status"].get("selfDeclaredMadeForKids"),
            "containsSyntheticMedia": draft["status"].get("containsSyntheticMedia"),
        },
        "video": None,
        "thumbnail_result": {"status": "skipped", "http_status": None, "error": None},
        "quota": pre["quota"],
        "attempts": attempts,
        "error": None,
        "boundary": {"public_visibility_change": False, "public_ready_claim": False},
        "rollback": "Delete the video in YouTube Studio (API deletion is not implemented).",
        "previous_receipt": str(archived) if archived else None,
    }
    try:
        token = access_token_provider()
        session = start_session(token, video_resource(draft), size, pre["media"]["mime"] or "video/*", transport)
        attempts.append({"action": "start_session", "result": 200, "at": _iso_now()})
        video = upload_media(
            session, media_path, size, pre["media"]["mime"] or "video/*", token, transport,
            sleep=sleep, attempts=attempts,
        )
    except Exception as exc:
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["finished_at"] = _iso_now()
        _write_json_atomic(receipt, record)
        raise UploadError(f"upload failed; receipt written to {receipt}: {exc}") from exc

    video_id = video.get("id")
    status = video.get("status") or {}
    record["video"] = {
        "id": video_id,
        "privacyStatus": status.get("privacyStatus"),
        "uploadStatus": status.get("uploadStatus"),
        "studio_url": f"https://studio.youtube.com/video/{video_id}/edit" if video_id else None,
        "watch_url": f"https://www.youtube.com/watch?v={video_id}" if video_id else None,
    }
    record["state"] = "uploaded"
    if status.get("privacyStatus") and status.get("privacyStatus") != draft["status"]["privacyStatus"]:
        record["privacy_mismatch"] = {
            "requested": draft["status"]["privacyStatus"],
            "returned": status.get("privacyStatus"),
        }

    thumb = draft.get("thumbnail")
    if thumb and not skip_thumbnail and video_id:
        thumb_path = Path(pre["thumbnail"]["path"])
        # 動画送信中にサムネが差し替わっていないか、送る直前に実ファイルで確かめる
        current = _sha256_file(thumb_path) if thumb_path.is_file() else None
        if current != pre["thumbnail"]["sha256"]:
            record["thumbnail_result"] = {
                "status": "failed",
                "http_status": None,
                "error": "thumbnail file changed since the upload preflight; not sent",
            }
        else:
            record["thumbnail_result"] = set_thumbnail(
                video_id, thumb_path, thumb.get("mime") or "image/jpeg", token, transport
            )
        attempts.append({"action": "thumbnails_set", "result": record["thumbnail_result"]["status"], "at": _iso_now()})
        if record["thumbnail_result"]["status"] != "set":
            record["state"] = "uploaded_thumbnail_failed"
    record["finished_at"] = _iso_now()
    _write_json_atomic(receipt, record)
    return record


def retry_thumbnail(
    receipt_path: Path,
    *,
    access_token_provider: Callable[[], str],
    transport: HttpTransport = urllib_transport,
) -> dict[str, Any]:
    """upload 済みで thumbnails.set だけ失敗した receipt に対し、サムネ設定をやり直す。"""
    record = json.loads(receipt_path.read_text(encoding="utf-8"))
    if record.get("state") not in UPLOADED_STATES or not (record.get("video") or {}).get("id"):
        raise UploadError("receipt has no uploaded video")
    thumb = record.get("thumbnail_input")
    if not thumb:
        raise UploadError("receipt has no thumbnail input")
    path = Path(thumb["path"])
    if _sha256_file(path) != thumb.get("sha256"):
        raise UploadError("thumbnail file changed since the upload preflight")
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    result = set_thumbnail(record["video"]["id"], path, mime, access_token_provider(), transport)
    record["thumbnail_result"] = result
    record.setdefault("attempts", []).append({"action": "thumbnails_set_retry", "result": result["status"], "at": _iso_now()})
    record["state"] = "uploaded" if result["status"] == "set" else "uploaded_thumbnail_failed"
    _write_json_atomic(receipt_path, record)
    return record
