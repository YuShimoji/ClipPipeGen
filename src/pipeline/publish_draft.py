"""PB-01 publish_draft schema v1: build / load / validate.

正本仕様: docs/SCHEMAS/v1/publish_draft.md

publish_draft は YouTube へ送る metadata（snippet・status）と、送る実ファイル
（動画・サムネ）と rights manifest の hash を 1 つにまとめた episode 単位の下書き。
外部送信はしない。upload は src/integrations/youtube/ が行う。
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .rights_manifest import (
    evaluate_compliance_binding,
    load_rights_manifest,
)
from .validation import ValidationIssue

SCHEMA_VERSION = "v1"
KIND = "clippipegen.publish_draft"

# v1 は private / unlisted だけ。public 化は OUT-03（未承認）の範囲。
ALLOWED_PRIVACY = ("private", "unlisted")
ALLOWED_LICENSE = ("youtube", "creativeCommon")

TITLE_MAX_CHARS = 100
DESCRIPTION_MAX_CHARS = 5000
TAGS_MAX_TOTAL_CHARS = 500
TAG_MAX_CHARS = 100
FORBIDDEN_TEXT_CHARS = ("<", ">")

THUMBNAIL_MAX_BYTES = 50 * 1024 * 1024  # thumbnails.set の上限
THUMBNAIL_RECOMMENDED_MAX_BYTES = 2 * 1024 * 1024  # Movies カテゴリと YouTube ヘルプの目安
THUMBNAIL_MIME_BY_SUFFIX = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
VIDEO_MIME_BY_SUFFIX = {
    ".mp4": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
}

DEFAULT_CATEGORY_ID = "24"  # Entertainment


class PublishDraftError(ValueError):
    """publish_draft を作れない入力（ファイル不在・型違い等）。"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_publish_draft(path: str | Path) -> dict[str, Any]:
    with Path(path).open("r", encoding="utf-8") as f:
        return json.load(f)


def save_publish_draft(draft: dict[str, Any], path: str | Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(draft, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, p)


def _rel_or_abs(target: Path, base: Path) -> str:
    """base からの相対パス（base 配下でなければ絶対パス）を / 区切りで返す。"""
    target = target.resolve()
    try:
        return target.relative_to(base.resolve()).as_posix()
    except ValueError:
        return target.as_posix()


def resolve_draft_path(value: str, draft_dir: Path) -> Path:
    p = Path(value)
    return p if p.is_absolute() else (draft_dir / p)


def _file_entry(path: Path, base: Path, mime: str) -> dict[str, Any]:
    return {
        "path": _rel_or_abs(path, base),
        "sha256": sha256_file(path),
        "size_bytes": path.stat().st_size,
        "mime": mime,
    }


def append_disclosures(description: str, disclosures: Iterable[str]) -> tuple[str, list[str]]:
    """本文に無い表記だけを末尾へ足す。返り値は (新しい本文, 足した表記)。"""
    added: list[str] = []
    text = description.rstrip()
    for d in disclosures:
        d = d.strip()
        if not d or d in text:
            continue
        added.append(d)
    if added:
        text = (text + "\n\n" if text else "") + "\n".join(added)
    return text, added


def build_publish_draft(
    *,
    episode_dir: Path,
    media_path: Path,
    title: str,
    description: str,
    made_for_kids: bool,
    contains_synthetic_media: bool,
    output_path: Path | None = None,
    thumbnail_path: Path | None = None,
    tags: Iterable[str] = (),
    category_id: str = DEFAULT_CATEGORY_ID,
    privacy_status: str = "private",
    default_language: str | None = None,
    license_: str = "youtube",
    embeddable: bool = True,
    include_disclosures: bool = True,
    rights_manifest_path: Path | None = None,
) -> dict[str, Any]:
    """episode の rights_manifest と実ファイルから publish_draft を組み立てる（書き込みはしない）。"""
    episode_dir = Path(episode_dir)
    out = Path(output_path) if output_path else episode_dir / "publish_draft.json"
    base = out.parent
    rights_path = Path(rights_manifest_path) if rights_manifest_path else episode_dir / "rights_manifest.json"

    if not media_path.is_file():
        raise PublishDraftError(f"media file not found: {media_path}")
    if thumbnail_path is not None and not thumbnail_path.is_file():
        raise PublishDraftError(f"thumbnail file not found: {thumbnail_path}")
    if not rights_path.is_file():
        raise PublishDraftError(f"rights_manifest not found: {rights_path}")

    rights = load_rights_manifest(rights_path)
    binding = evaluate_compliance_binding(rights)
    disclosures = [
        d.get("text", "")
        for d in rights.get("required_disclosures") or []
        if isinstance(d, dict)
    ]
    added: list[str] = []
    if include_disclosures:
        description, added = append_disclosures(description, disclosures)

    video_mime = VIDEO_MIME_BY_SUFFIX.get(media_path.suffix.lower(), "video/*")
    thumbnail = None
    if thumbnail_path is not None:
        mime = THUMBNAIL_MIME_BY_SUFFIX.get(thumbnail_path.suffix.lower(), "application/octet-stream")
        thumbnail = _file_entry(thumbnail_path, base, mime)

    snippet: dict[str, Any] = {
        "title": title,
        "description": description,
        "tags": [t for t in (s.strip() for s in tags) if t],
        "categoryId": str(category_id),
    }
    if default_language:
        snippet["defaultLanguage"] = default_language

    now = datetime.now(timezone.utc).isoformat()
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": KIND,
        "episode_id": rights.get("episode_id"),
        "created_at": now,
        "media": _file_entry(media_path, base, video_mime),
        "thumbnail": thumbnail,
        "rights": {
            "rights_manifest_path": _rel_or_abs(rights_path, base),
            "content_sha256": binding["current_content_sha256"],
            "compliance_status": binding["compliance_status"],
            "binding_state": binding["state"],
            "required_disclosures": disclosures,
            "disclosures_appended": added,
        },
        "snippet": snippet,
        "status": {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": made_for_kids,
            "containsSyntheticMedia": contains_synthetic_media,
            "license": license_,
            "embeddable": embeddable,
        },
    }


def tags_total_chars(tags: list[str]) -> int:
    """YouTube の tags 上限の数え方: 区切りの "," と、空白入りタグの引用符 2 文字を含める。"""
    if not tags:
        return 0
    total = sum(len(t) + (2 if " " in t else 0) for t in tags)
    return total + (len(tags) - 1)


def _issue(code: str, field: str, message: str, severity: str = "error") -> ValidationIssue:
    return ValidationIssue(code=code, field=field, message=message, severity=severity)


def validate_publish_draft(
    draft: dict[str, Any],
    *,
    draft_dir: Path | None = None,
    check_files: bool = True,
) -> list[ValidationIssue]:
    """schema・YouTube 側の上限・実ファイル hash を検証する。

    error は upload に渡せない不備。warning は readback（rights の値・推奨超過等）で、
    rights の値では error にしない。
    """
    issues: list[ValidationIssue] = []
    if draft.get("schema_version") != SCHEMA_VERSION:
        issues.append(_issue("SCHEMA_VERSION_MISMATCH", "schema_version", f"expected {SCHEMA_VERSION!r}"))
    if draft.get("kind") != KIND:
        issues.append(_issue("KIND_MISMATCH", "kind", f"expected {KIND!r}"))
    if not draft.get("episode_id"):
        issues.append(_issue("EPISODE_ID_MISSING", "episode_id", "episode_id is required"))

    issues.extend(_validate_snippet(draft.get("snippet")))
    issues.extend(_validate_status(draft.get("status")))
    issues.extend(_validate_rights_block(draft.get("rights"), draft.get("snippet")))

    media = draft.get("media")
    if not isinstance(media, dict):
        issues.append(_issue("MEDIA_MISSING", "media", "media object is required"))
    thumb = draft.get("thumbnail")
    if thumb is not None and not isinstance(thumb, dict):
        issues.append(_issue("THUMBNAIL_NOT_OBJECT", "thumbnail", "thumbnail must be object or null"))
    if thumb is None:
        issues.append(
            _issue("THUMBNAIL_NOT_SET", "thumbnail", "no thumbnail; thumbnails.set will be skipped", "warning")
        )

    if check_files and draft_dir is not None:
        if isinstance(media, dict):
            issues.extend(_check_file(media, "media", draft_dir))
        if isinstance(thumb, dict):
            issues.extend(_check_file(thumb, "thumbnail", draft_dir))
            issues.extend(_check_thumbnail(thumb))
        rights = draft.get("rights")
        if isinstance(rights, dict) and rights.get("rights_manifest_path"):
            issues.extend(_check_rights_current(rights, draft_dir))
    return issues


def _validate_text(value: Any, field: str, max_chars: int, required: bool) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not isinstance(value, str):
        issues.append(_issue("TEXT_NOT_STRING", field, "must be string"))
        return issues
    if required and not value.strip():
        issues.append(_issue("TEXT_EMPTY", field, "must not be empty"))
    if len(value) > max_chars:
        issues.append(_issue("TEXT_TOO_LONG", field, f"{len(value)} chars > {max_chars}"))
    bad = [c for c in FORBIDDEN_TEXT_CHARS if c in value]
    if bad:
        issues.append(_issue("TEXT_FORBIDDEN_CHAR", field, f"YouTube rejects {''.join(bad)!r}"))
    return issues


def _validate_snippet(snippet: Any) -> list[ValidationIssue]:
    if not isinstance(snippet, dict):
        return [_issue("SNIPPET_MISSING", "snippet", "snippet object is required")]
    issues = _validate_text(snippet.get("title"), "snippet.title", TITLE_MAX_CHARS, True)
    issues += _validate_text(snippet.get("description", ""), "snippet.description", DESCRIPTION_MAX_CHARS, False)

    tags = snippet.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        issues.append(_issue("TAGS_INVALID", "snippet.tags", "must be array of strings"))
    else:
        total = tags_total_chars(tags)
        if total > TAGS_MAX_TOTAL_CHARS:
            issues.append(_issue("TAGS_TOO_LONG", "snippet.tags", f"{total} chars > {TAGS_MAX_TOTAL_CHARS}"))
        seen: set[str] = set()
        for i, t in enumerate(tags):
            if len(t) > TAG_MAX_CHARS:
                issues.append(_issue("TAG_DROPPED_BY_YOUTUBE", f"snippet.tags[{i}]", "over 100 chars; YouTube drops it", "warning"))
            elif len(t) == 1 and ord(t) < 0x100:
                issues.append(_issue("TAG_DROPPED_BY_YOUTUBE", f"snippet.tags[{i}]", "single Latin-1 char; YouTube drops it", "warning"))
            if t.lower() in seen:
                issues.append(_issue("TAG_DUPLICATE", f"snippet.tags[{i}]", "duplicate; YouTube drops it", "warning"))
            seen.add(t.lower())

    cat = snippet.get("categoryId")
    if not isinstance(cat, str) or not cat.isdigit():
        issues.append(_issue("CATEGORY_ID_INVALID", "snippet.categoryId", "must be a numeric string"))
    return issues


def _validate_status(status: Any) -> list[ValidationIssue]:
    if not isinstance(status, dict):
        return [_issue("STATUS_MISSING", "status", "status object is required")]
    issues: list[ValidationIssue] = []
    privacy = status.get("privacyStatus")
    if privacy == "public":
        issues.append(
            _issue("PRIVACY_PUBLIC_NOT_SUPPORTED", "status.privacyStatus", "v1 uploads private/unlisted only; public is OUT-03")
        )
    elif privacy not in ALLOWED_PRIVACY:
        issues.append(_issue("PRIVACY_INVALID", "status.privacyStatus", f"must be one of {list(ALLOWED_PRIVACY)}"))
    for key in ("selfDeclaredMadeForKids", "containsSyntheticMedia", "embeddable"):
        if not isinstance(status.get(key), bool):
            issues.append(_issue("STATUS_BOOL_REQUIRED", f"status.{key}", "explicit boolean is required"))
    if status.get("license") not in ALLOWED_LICENSE:
        issues.append(_issue("LICENSE_INVALID", "status.license", f"must be one of {list(ALLOWED_LICENSE)}"))
    if "publishAt" in status:
        issues.append(_issue("PUBLISH_AT_NOT_SUPPORTED", "status.publishAt", "scheduled publishing is outside v1"))
    return issues


def _validate_rights_block(rights: Any, snippet: Any) -> list[ValidationIssue]:
    if not isinstance(rights, dict):
        return [_issue("RIGHTS_MISSING", "rights", "rights object is required")]
    issues: list[ValidationIssue] = []
    if not rights.get("rights_manifest_path"):
        issues.append(_issue("RIGHTS_MANIFEST_PATH_MISSING", "rights.rights_manifest_path", "required"))
    if not isinstance(rights.get("content_sha256"), str):
        issues.append(_issue("RIGHTS_CONTENT_SHA256_MISSING", "rights.content_sha256", "required"))
    description = snippet.get("description", "") if isinstance(snippet, dict) else ""
    for i, d in enumerate(rights.get("required_disclosures") or []):
        if isinstance(d, str) and d.strip() and d.strip() not in (description or ""):
            issues.append(
                _issue("DISCLOSURE_NOT_IN_DESCRIPTION", f"rights.required_disclosures[{i}]", "required disclosure is not in the description", "warning")
            )
    return issues


def _check_file(entry: dict[str, Any], field: str, draft_dir: Path) -> list[ValidationIssue]:
    path_value = entry.get("path")
    if not isinstance(path_value, str) or not path_value:
        return [_issue("FILE_PATH_MISSING", f"{field}.path", "required")]
    path = resolve_draft_path(path_value, draft_dir)
    if not path.is_file():
        return [_issue("FILE_NOT_FOUND", f"{field}.path", f"not found: {path}")]
    issues: list[ValidationIssue] = []
    if path.stat().st_size != entry.get("size_bytes"):
        issues.append(_issue("FILE_SIZE_MISMATCH", f"{field}.size_bytes", "file changed after the draft was built"))
    if sha256_file(path) != entry.get("sha256"):
        issues.append(_issue("FILE_SHA256_MISMATCH", f"{field}.sha256", "file changed after the draft was built"))
    return issues


def _check_thumbnail(entry: dict[str, Any]) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if entry.get("mime") not in ("image/jpeg", "image/png"):
        issues.append(_issue("THUMBNAIL_MIME_UNSUPPORTED", "thumbnail.mime", "use .jpg/.jpeg/.png"))
    size = entry.get("size_bytes") or 0
    if size > THUMBNAIL_MAX_BYTES:
        issues.append(_issue("THUMBNAIL_TOO_LARGE", "thumbnail.size_bytes", "over 50 MiB"))
    elif size > THUMBNAIL_RECOMMENDED_MAX_BYTES:
        issues.append(_issue("THUMBNAIL_OVER_2MB", "thumbnail.size_bytes", "over 2 MiB; rejected for Movies category and above YouTube's recommendation", "warning"))
    return issues


def _check_rights_current(rights: dict[str, Any], draft_dir: Path) -> list[ValidationIssue]:
    path = resolve_draft_path(rights["rights_manifest_path"], draft_dir)
    if not path.is_file():
        return [_issue("RIGHTS_MANIFEST_NOT_FOUND", "rights.rights_manifest_path", f"not found: {path}")]
    binding = evaluate_compliance_binding(load_rights_manifest(path))
    issues: list[ValidationIssue] = []
    if binding["current_content_sha256"] != rights.get("content_sha256"):
        issues.append(
            _issue("RIGHTS_MANIFEST_CHANGED", "rights.content_sha256", "rights_manifest changed after the draft was built; rebuild the draft")
        )
    if binding["state"] != "current":
        issues.append(
            _issue("RIGHTS_BINDING_NOT_CURRENT", "rights.binding_state", f"compliance binding is {binding['state']} (status={binding['compliance_status']})", "warning")
        )
    return issues
