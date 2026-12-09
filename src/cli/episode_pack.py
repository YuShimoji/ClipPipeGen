"""SH-02 build-episode-pack / validate-episode-pack."""

from __future__ import annotations

import argparse
import json
import sys

from src.pipeline.episode_pack import (
    EpisodePackError,
    build_episode_pack,
    validate_episode_pack,
)


def run_build(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="build-episode-pack",
        description=(
            "Write episode_pack.json linking every artifact of one episode by path and "
            "SHA-256 (rights → source → transcript → edit_pack → render → export → "
            "thumbnail → publish draft → upload receipt) plus SH-11 decision receipts. "
            "Readback only; approves nothing."
        ),
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--output", help="default: <episode-dir>/episode_pack.json")
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args(argv)

    try:
        result = build_episode_pack(
            episode_dir=args.episode_dir,
            base_dir=args.base_dir,
            output_path=args.output,
            dry_run=args.dry_run,
        )
    except EpisodePackError as exc:
        print(f"build-episode-pack: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    pack = result["pack"]
    done = pack["completeness"]
    print(f"episode: {pack['episode_id']}")
    print(f"pack: {result['pack_path']} ({'written' if result['written'] else 'dry run'})")
    print(f"linked: {done['linked_count']}/{done['slot_count']} slots; north star linked: {str(done['north_star_linked']).lower()}")
    for name, item in pack["artifacts"].items():
        mark = item["path"] if item["exists"] else "(missing)"
        print(f"  {name:<22} {mark}")
    print(f"source media: {len(pack['source_media'])}; decisions: {len(pack['decisions'])}")
    for decision in pack["decisions"]:
        print(f"  decision {decision['kind']}={decision['verdict']} [{decision['state']}] {decision['path']}")
    return 0


def run_validate(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="validate-episode-pack",
        description="Re-hash the files linked by episode_pack.json: exit 0 current, 1 stale, 2 invalid.",
    )
    parser.add_argument("--pack", help="episode_pack.json path")
    parser.add_argument("--episode-dir", help="shortcut for <episode-dir>/episode_pack.json")
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--deep", action="store_true", help="also re-hash source media (slow for long videos)")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    args = parser.parse_args(argv)
    if not args.pack and not args.episode_dir:
        parser.error("--pack or --episode-dir is required")
    pack_path = args.pack or f"{args.episode_dir.rstrip('/').rstrip(chr(92))}/episode_pack.json"

    try:
        result = validate_episode_pack(pack_path=pack_path, base_dir=args.base_dir, deep=args.deep)
    except EpisodePackError as exc:
        print(f"validate-episode-pack: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"state: {result['state']}")
        print(f"reason: {result['reason']}")
        for change in result.get("changes") or []:
            print(f"  {change['slot']}: {change['change']}")
    return {"current": 0, "stale": 1}.get(result["state"], 2)
