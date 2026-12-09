"""build-publish-draft subcommand: PB-01 publish_draft.json を作る（外部送信なし）。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.pipeline.publish_draft import (
    ALLOWED_PRIVACY,
    DEFAULT_CATEGORY_ID,
    PublishDraftError,
    build_publish_draft,
    save_publish_draft,
    sha256_file,
    validate_publish_draft,
)


def _yes_no(value: str) -> bool:
    return value == "yes"


def _thumbnail_from_export(path: Path) -> Path:
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("errors"):
        raise PublishDraftError(f"thumbnail_export has errors: {data['errors']}")
    image = data.get("output_image") or {}
    image_path = Path(image.get("path") or "")
    if not image_path.is_file():
        raise PublishDraftError(f"thumbnail_export output_image not found: {image_path}")
    if image.get("sha256") and sha256_file(image_path) != image["sha256"]:
        raise PublishDraftError("thumbnail_export output_image changed after export")
    return image_path


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="build-publish-draft",
        description=(
            "Build publish_draft.json (YouTube snippet/status + media/thumbnail/"
            "rights_manifest hashes). Does not contact YouTube."
        ),
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--media", required=True, help="アップロードする動画ファイル")
    thumb = parser.add_mutually_exclusive_group()
    thumb.add_argument("--thumbnail", help="サムネ画像（.jpg / .png）")
    thumb.add_argument("--thumbnail-export", help="finalize-thumbnail の thumbnail_export.json")
    parser.add_argument("--title", required=True)
    desc = parser.add_mutually_exclusive_group()
    desc.add_argument("--description", default="")
    desc.add_argument("--description-file")
    parser.add_argument("--tag", action="append", default=[], help="繰り返し指定できる")
    parser.add_argument("--category-id", default=DEFAULT_CATEGORY_ID)
    parser.add_argument("--privacy", choices=ALLOWED_PRIVACY, default="private")
    parser.add_argument("--made-for-kids", choices=("yes", "no"), required=True)
    parser.add_argument("--synthetic-media", choices=("yes", "no"), required=True)
    parser.add_argument("--default-language")
    parser.add_argument(
        "--no-disclosures",
        action="store_true",
        help="rights_manifest.required_disclosures を概要欄へ足さない",
    )
    parser.add_argument("--output", help="既定: <episode-dir>/publish_draft.json")
    parser.add_argument("--force", action="store_true", help="既存の publish_draft.json を上書きする")
    args = parser.parse_args(argv)

    episode_dir = Path(args.episode_dir)
    output = Path(args.output) if args.output else episode_dir / "publish_draft.json"
    if output.exists() and not args.force:
        print(f"refusing to overwrite existing draft: {output} (use --force)", file=sys.stderr)
        return 1

    description = args.description
    if args.description_file:
        description = Path(args.description_file).read_text(encoding="utf-8")

    try:
        thumbnail = None
        if args.thumbnail:
            thumbnail = Path(args.thumbnail)
        elif args.thumbnail_export:
            thumbnail = _thumbnail_from_export(Path(args.thumbnail_export))
        draft = build_publish_draft(
            episode_dir=episode_dir,
            media_path=Path(args.media),
            thumbnail_path=thumbnail,
            title=args.title,
            description=description,
            tags=args.tag,
            category_id=args.category_id,
            privacy_status=args.privacy,
            made_for_kids=_yes_no(args.made_for_kids),
            contains_synthetic_media=_yes_no(args.synthetic_media),
            default_language=args.default_language,
            include_disclosures=not args.no_disclosures,
            output_path=output,
        )
    except (PublishDraftError, OSError, json.JSONDecodeError) as exc:
        print(f"build-publish-draft failed: {exc}", file=sys.stderr)
        return 1

    issues = validate_publish_draft(draft, draft_dir=output.parent)
    errors = [i for i in issues if i.severity == "error"]
    save_publish_draft(draft, output)
    print(f"written: {output}")
    for i in issues:
        print(f"  [{i.severity}] {i.code} @ {i.field}: {i.message}")
    return 1 if errors else 0
