"""update-rights-manifest subcommand: CR-03 rights_manifest の入力補助。

source_video の各欄（yt-dlp の info.json からの充填を含む）、talent・第三者 IP・必須表記の
追加を JSON 手編集なしで行う。値の判断（permitted 等）は本人が入力し、ここでは推定しない。
書き込み後に schema を検証して結果を表示する（値では止めない）。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.pipeline.rights_manifest import (
    VALID_AGENCIES,
    VALID_DISCLOSURE_KINDS,
    VALID_THIRD_PARTY_KINDS,
    VALID_VOD_STATUS,
    evaluate_compliance_binding,
    load_rights_manifest,
    save_rights_manifest,
    validate_rights_manifest,
)

# yt-dlp info.json の availability / live_status → rights_manifest の値
_AVAILABILITY_TO_VOD = {
    "public": "public",
    "unlisted": "unlisted",
    "private": "private",
    "subscriber_only": "members_only",
    "premium_only": "members_only",
    "needs_auth": "private",
}


def source_video_from_info_json(info: dict[str, Any]) -> dict[str, Any]:
    """yt-dlp --write-info-json の出力から source_video の欄を作る（無い欄は入れない）。"""
    out: dict[str, Any] = {}
    url = info.get("webpage_url") or info.get("original_url")
    if url:
        out["url"] = url
    if info.get("extractor_key", "").lower() == "youtube" or "youtube.com" in (url or ""):
        out["platform"] = "youtube"
    for key, src in (("title", "title"), ("channel", "channel"), ("channel_id", "channel_id")):
        if info.get(src):
            out[key] = info[src]
    if not out.get("channel") and info.get("uploader"):
        out["channel"] = info["uploader"]
    vod = _AVAILABILITY_TO_VOD.get(info.get("availability") or "")
    if vod:
        out["vod_status"] = vod
        out["membership_only"] = vod == "members_only"
    live = info.get("live_status")
    if live:
        out["is_archived_live"] = live == "was_live"
    if info.get("duration") is not None:
        out["duration_seconds"] = info["duration"]
    date = info.get("upload_date")
    if isinstance(date, str) and len(date) == 8 and date.isdigit():
        out["uploaded_at"] = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    return out


def _yes_no(v: str | None) -> bool | None:
    return None if v is None else v == "yes"


def _load_json_arg(value: str, what: str) -> dict[str, Any]:
    try:
        data = json.loads(value)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{what} must be a JSON object: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{what} must be a JSON object")
    return data


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="update-rights-manifest",
        description="Fill source_video and append talents / third-party IP / disclosures in rights_manifest.json.",
    )
    parser.add_argument("--rights-manifest", required=True)
    parser.add_argument("--from-info-json", help="yt-dlp --write-info-json の出力から source_video を埋める")
    parser.add_argument("--source-url")
    parser.add_argument("--source-title")
    parser.add_argument("--channel")
    parser.add_argument("--channel-id")
    parser.add_argument("--vod-status", choices=sorted(VALID_VOD_STATUS))
    parser.add_argument("--membership-only", choices=("yes", "no"))
    parser.add_argument("--archived-live", choices=("yes", "no"))
    parser.add_argument("--talent-name")
    parser.add_argument("--talent-agency", choices=sorted(VALID_AGENCIES))
    parser.add_argument("--talent-guideline-url")
    parser.add_argument("--talent-guideline-checked-at", help="YYYY-MM-DD（既定: 今日）")
    parser.add_argument(
        "--add-third-party-ip",
        action="append",
        default=[],
        help='JSON: {"kind":"game","name":"…","rights_holder":"…","permitted":true,"policy_url":"…"}',
    )
    parser.add_argument(
        "--add-disclosure",
        action="append",
        default=[],
        metavar="KIND=TEXT",
        help=f"KIND は {sorted(VALID_DISCLOSURE_KINDS)}",
    )
    args = parser.parse_args(argv)

    path = Path(args.rights_manifest)
    try:
        manifest = load_rights_manifest(path)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"update-rights-manifest failed: {exc}", file=sys.stderr)
        return 1
    before = evaluate_compliance_binding(manifest)
    changes: list[str] = []

    try:
        sv = manifest.setdefault("source_video", {})
        if args.from_info_json:
            info = json.loads(Path(args.from_info_json).read_text(encoding="utf-8"))
            filled = source_video_from_info_json(info)
            sv.update(filled)
            changes.append(f"source_video from info.json: {sorted(filled)}")
        for key, value in (
            ("url", args.source_url),
            ("title", args.source_title),
            ("channel", args.channel),
            ("channel_id", args.channel_id),
            ("vod_status", args.vod_status),
            ("membership_only", _yes_no(args.membership_only)),
            ("is_archived_live", _yes_no(args.archived_live)),
        ):
            if value is not None:
                sv[key] = value
                changes.append(f"source_video.{key}")

        talent_fields = (args.talent_name, args.talent_agency, args.talent_guideline_url)
        if any(talent_fields):
            if not all(talent_fields):
                raise ValueError("--talent-name, --talent-agency, --talent-guideline-url are required together")
            talent = {
                "name": args.talent_name,
                "agency": args.talent_agency,
                "guideline_url": args.talent_guideline_url,
                "guideline_version_checked_at": args.talent_guideline_checked_at
                or datetime.now(timezone.utc).date().isoformat(),
                "individual_policy_notes": [],
            }
            talents = manifest.setdefault("talents", [])
            if any(t.get("name") == talent["name"] for t in talents if isinstance(t, dict)):
                raise ValueError(f"talent already exists: {talent['name']}")
            talents.append(talent)
            changes.append(f"talents += {talent['name']}")

        for raw in args.add_third_party_ip:
            ip = _load_json_arg(raw, "--add-third-party-ip")
            if ip.get("kind") not in VALID_THIRD_PARTY_KINDS:
                raise ValueError(f"third party kind must be one of {sorted(VALID_THIRD_PARTY_KINDS)}")
            if not isinstance(ip.get("permitted"), bool):
                raise ValueError("third party IP needs an explicit boolean 'permitted' (the owner's record)")
            manifest.setdefault("third_party_ip", []).append(ip)
            changes.append(f"third_party_ip += {ip.get('name')}")

        for raw in args.add_disclosure:
            kind, sep, text = raw.partition("=")
            if not sep or kind not in VALID_DISCLOSURE_KINDS or not text.strip():
                raise ValueError(f"--add-disclosure must be KIND=TEXT with KIND in {sorted(VALID_DISCLOSURE_KINDS)}")
            disclosures = manifest.setdefault("required_disclosures", [])
            if not any(d.get("text") == text for d in disclosures if isinstance(d, dict)):
                disclosures.append({"kind": kind, "text": text})
                changes.append(f"required_disclosures += {kind}")
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"update-rights-manifest failed: {exc}", file=sys.stderr)
        return 1

    if not changes:
        print("no changes requested")
        return 0
    manifest["updated_at"] = datetime.now(timezone.utc).isoformat()
    save_rights_manifest(manifest, path)
    after = evaluate_compliance_binding(manifest)
    print(f"updated: {path}")
    for c in changes:
        print(f"  {c}")
    issues = validate_rights_manifest(manifest)
    print("schema: OK" if not issues else f"schema issues ({len(issues)}):")
    for i in issues:
        print(f"  [{i.severity}] {i.code} @ {i.field}: {i.message}")
    if before["state"] == "current" and after["state"] == "stale":
        print(
            f"note: compliance_check.status={after['compliance_status']} now refers to older content; "
            "re-run set-compliance after review"
        )
    return 0
