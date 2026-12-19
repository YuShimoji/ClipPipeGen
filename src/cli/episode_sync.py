"""push-episode / pull-episode / episode-sync-status / list-shared-episodes."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from src.pipeline.episode_sync import SyncError, list_shared, pull, push, shared_root, status

ROOT_HELP = "shared folder every machine sees (e.g. the Google Drive for desktop folder); default: $CLIPPIPEGEN_SHARED_ROOT"


def _emit(result: Any) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _fail(prog: str, exc: SyncError) -> int:
    _emit({"ok": False, "code": exc.code, "error": str(exc), **exc.detail})
    print(f"{prog}: {exc}", file=sys.stderr)
    return 2


def run_push(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="push-episode", description="Copy this episode to the shared folder so another machine can carry on.")
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--shared-root")
    parser.add_argument("--machine", help="name recorded as pushed_from (default: this computer's name)")
    parser.add_argument("--force", action="store_true", help="push even though another machine pushed since the last sync")
    args = parser.parse_args(argv)
    try:
        _emit({"ok": True, **push(episode_dir=args.episode_dir, root=shared_root(args.shared_root), machine=args.machine, force=args.force)})
    except SyncError as exc:
        return _fail("push-episode", exc)
    return 0


def run_pull(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="pull-episode", description="Restore an episode from the shared folder to episodes/<id>/ on this machine.")
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--episodes-dir", default="episodes")
    parser.add_argument("--shared-root")
    parser.add_argument("--force", action="store_true", help="overwrite local files changed since the last sync")
    args = parser.parse_args(argv)
    try:
        result = pull(episode_id=args.episode_id, episodes_dir=args.episodes_dir, root=shared_root(args.shared_root), force=args.force)
    except SyncError as exc:
        return _fail("pull-episode", exc)
    _emit({"ok": result["state"] == "pulled", **result})
    return 0 if result["state"] == "pulled" else 1


def run_status(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="episode-sync-status", description="in_sync / push_needed / pull_needed / both_changed / not_shared")
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--shared-root")
    args = parser.parse_args(argv)
    try:
        _emit(status(episode_dir=args.episode_dir, root=shared_root(args.shared_root)))
    except SyncError as exc:
        return _fail("episode-sync-status", exc)
    return 0


def run_list(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="list-shared-episodes", description="Episodes on the shared folder, with who pushed last.")
    parser.add_argument("--shared-root")
    args = parser.parse_args(argv)
    try:
        _emit(list_shared(shared_root(args.shared_root)))
    except SyncError as exc:
        return _fail("list-shared-episodes", exc)
    return 0
