"""build-publish-draft subcommand: PB-01 publish_draft.json を作る（外部送信なし）。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from src.integrations.render.thumbnail_export import finalize_thumbnail
from src.pipeline.publish_draft import (
    ALLOWED_PRIVACY,
    DEFAULT_CATEGORY_ID,
    PublishDraftError,
    build_publish_draft,
    media_from_production_render,
    preview_source,
    save_publish_draft,
    thumbnail_from_export,
    validate_publish_draft,
)


def _yes_no(value: str) -> bool:
    return value == "yes"


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="build-publish-draft",
        description=(
            "Build publish_draft.json (YouTube snippet/status + media/thumbnail/"
            "rights_manifest hashes). Does not contact YouTube."
        ),
    )
    parser.add_argument("--episode-dir", required=True)
    media = parser.add_mutually_exclusive_group()
    media.add_argument("--entry-id", help="make-preview-entry の entry_id または latest（既定）")
    parser.add_argument("--base-dir", default=".", help="make-preview-entry と同じ基準フォルダ")
    media.add_argument(
        "--production-render",
        help="render-production の出力フォルダ（production_render_receipt.json の sha256 と動画を照合する）",
    )
    media.add_argument("--media", help="アップロードする動画ファイル（receipt を使わない場合）")
    thumb = parser.add_mutually_exclusive_group()
    thumb.add_argument("--thumbnail", help="サムネ画像（.jpg / .png）")
    thumb.add_argument("--thumbnail-export", help="finalize-thumbnail の thumbnail_export.json")
    parser.add_argument("--title")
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

    from_entry = not (args.media or args.production_render)
    if from_entry and (args.title is not None or args.thumbnail or args.thumbnail_export or args.privacy != "private"):
        parser.error("preview entry supplies title and thumbnail and requires private privacy")
    if not from_entry and not args.title:
        parser.error("--title is required with --media or --production-render")
    base = Path(args.base_dir).resolve()
    episode_dir = base / args.episode_dir
    output = Path(args.output) if args.output else episode_dir / "publish_draft.json"
    if output.exists() and not args.force:
        print(f"refusing to overwrite existing draft: {output} (use --force)", file=sys.stderr)
        return 1

    description = args.description
    if args.description_file:
        description = Path(args.description_file).read_text(encoding="utf-8")

    try:
        thumbnail = None
        export_ref = None
        if args.thumbnail:
            thumbnail = Path(args.thumbnail)
        elif args.thumbnail_export:
            thumbnail, export_ref = thumbnail_from_export(Path(args.thumbnail_export))
        render_ref = None
        if from_entry:
            selector = args.entry_id or "latest"
            entry, video, source = preview_source(episode_dir, base, selector)
            media_path, render_ref = media_from_production_render(video.parent, require_passed=True)
            if media_path.resolve().parent != video.parent or render_ref["video_sha256"] != entry["output_sha256"]:
                raise PublishDraftError("production receipt video differs from preview entry")
            args.title = entry["title"]
            thumbnail = source.with_name("publish_" + entry["thumbnail"]["sha256"] + ".jpg")
            result = finalize_thumbnail(source, thumbnail)
            if result["errors"]:
                raise PublishDraftError(f"preview thumbnail export failed: {result['errors']}")
            if result["source_image"]["sha256"] != entry["thumbnail"]["sha256"]:
                raise PublishDraftError("preview thumbnail changed during export")
        elif args.production_render:
            media_path, render_ref = media_from_production_render(Path(args.production_render))
        else:
            media_path = Path(args.media)
        draft = build_publish_draft(
            episode_dir=episode_dir,
            media_path=media_path,
            production_render=render_ref,
            thumbnail_export=export_ref,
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
        if from_entry:
            draft["preview_entry"] = {
                "episode": Path(os.path.relpath(episode_dir, output.parent)).as_posix(),
                "base": Path(os.path.relpath(base, output.parent)).as_posix(),
                "selector": selector,
                "entry_id": entry["entry_id"],
                "output_id": entry["output_id"],
                "source_sha256": entry["thumbnail"]["sha256"],
                "final_sha256": result["output_image"]["sha256"],
            }
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        print(f"build-publish-draft failed: {exc}", file=sys.stderr)
        return 1

    issues = validate_publish_draft(draft, draft_dir=output.parent)
    errors = [i for i in issues if i.severity == "error"]
    if not (from_entry and errors):
        save_publish_draft(draft, output)
        print(f"written: {output}")
    for i in issues:
        print(f"  [{i.severity}] {i.code} @ {i.field}: {i.message}")
    return 1 if errors else 0
