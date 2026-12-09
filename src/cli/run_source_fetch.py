"""run-source-fetch subcommand (EWS-06).

Connects an EWS-04 fetch-prep plan to the actual INT-02 fetch CLIs. Fetch runs
only when the workspace's prep plan is `ready_for_future_private_fetch_plan`
and the recorded source identity decision is still `ok` with fetch prep
allowed. Rights status is recorded by each fetch, not used as a gate.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path

from src.pipeline.episode_workspace import EpisodeWorkspaceError
from src.pipeline.source_fetch_run import (
    DEFAULT_MATERIAL_IDS,
    KINDS,
    FetchOptions,
    check_readiness,
    run_source_fetch,
)


def _cli_runner(subcommand: str, argv: list[str]) -> int:
    from src.cli import fetch_source_audio, fetch_source_subtitles, fetch_source_video

    commands = {
        "fetch-source-video": fetch_source_video.run,
        "fetch-source-audio": fetch_source_audio.run,
        "fetch-source-subtitles": fetch_source_subtitles.run,
    }
    print(f"--- {subcommand}", file=sys.stderr)
    # 子 CLI の出力は stderr へ流し、stdout は run-source-fetch の結果だけにする
    with contextlib.redirect_stdout(sys.stderr):
        return commands[subcommand](argv)


def tool_args(yt_dlp_path: str | None, ffmpeg_path: str | None, ffprobe_path: str | None) -> dict[str, list[str]]:
    """Fetch mode and tool paths per kind (kept in the CLI layer, not in src/pipeline)."""

    common = ["--yt-dlp-path", yt_dlp_path] if yt_dlp_path else []
    return {
        "video": ["--mode", "yt-dlp-video", *common, *(["--ffprobe-path", ffprobe_path] if ffprobe_path else [])],
        "audio": ["--mode", "yt-dlp-audio", *common, *(["--ffmpeg-path", ffmpeg_path] if ffmpeg_path else [])],
        "subtitles": list(common),
    }


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="run-source-fetch",
        description=(
            "Fetch source video / audio / subtitle track for a workspace whose "
            "fetch-prep plan is ready and whose source identity decision is ok."
        ),
    )
    parser.add_argument("--workspace", required=True, help="episodes/<episode_id> workspace path")
    parser.add_argument(
        "--only",
        action="append",
        choices=KINDS,
        help="fetch only these kinds (repeatable); default: video, audio, subtitles",
    )
    for kind in KINDS:
        parser.add_argument(
            f"--{kind}-material-id",
            default=DEFAULT_MATERIAL_IDS[kind],
            help=f"material id for {kind} (default {DEFAULT_MATERIAL_IDS[kind]})",
        )
    parser.add_argument("--lang", default="ja", help="subtitle language (default ja)")
    parser.add_argument(
        "--prefer",
        default="manual",
        choices=("manual", "auto", "manual-only", "auto-only"),
        help="subtitle track preference (default manual)",
    )
    parser.add_argument("--section", help="INT-02j: video/audio only START-END (subtitles stay full length)")
    parser.add_argument("--yt-dlp-path")
    parser.add_argument("--ffmpeg-path")
    parser.add_argument("--ffprobe-path")
    parser.add_argument("--registered-by")
    parser.add_argument(
        "--init-rights-skeleton",
        action="store_true",
        help="create a pending rights_manifest.json skeleton (init-episode) when missing",
    )
    parser.add_argument("--check", action="store_true", help="only report readiness; fetch nothing")
    parser.add_argument("--dry-run", action="store_true", help="run each fetch CLI with --dry-run")
    parser.add_argument("--force", action="store_true", help="re-fetch material ids already in the ledger")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    args = parser.parse_args(argv)

    workspace = Path(args.workspace)
    if args.init_rights_skeleton and not (workspace / "rights_manifest.json").exists():
        from src.cli import init_episode

        code = init_episode.run(
            ["--episode-id", workspace.name, "--root", workspace.parent.as_posix()]
        )
        if code != 0:
            return code

    try:
        readiness = check_readiness(workspace)
    except EpisodeWorkspaceError as exc:
        print(f"run-source-fetch failed: {exc}", file=sys.stderr)
        return 1
    if args.check or not readiness["ok"]:
        payload = {
            "ready": readiness["ok"],
            "episode_id": readiness["episode_id"],
            "issues": readiness["issues"],
            "decision_snapshot": readiness["decision_snapshot"],
            "rights_manifest_present": readiness["rights_manifest_present"],
        }
        _print(payload, args.format)
        return 0 if readiness["ok"] else 1

    options = FetchOptions(
        kinds=tuple(dict.fromkeys(args.only)) if args.only else KINDS,
        material_ids={kind: getattr(args, f"{kind}_material_id") for kind in KINDS},
        language=args.lang,
        prefer=args.prefer,
        extra_args=tool_args(args.yt_dlp_path, args.ffmpeg_path, args.ffprobe_path),
        registered_by=args.registered_by,
        force=args.force,
        section=args.section,
    )
    try:
        result = run_source_fetch(
            workspace=workspace, options=options, cli_runner=_cli_runner, dry_run=args.dry_run
        )
    except EpisodeWorkspaceError as exc:
        print(f"run-source-fetch failed: {exc}", file=sys.stderr)
        return 1
    _print(result, args.format)
    return 0 if result["outcome"] in ("complete", "dry_run_ok") else 1


def _print(payload: dict, fmt: str) -> None:
    if fmt == "json":
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=2, default=str)
        sys.stdout.write("\n")
        return
    for key, value in payload.items():
        if key == "steps":
            for step in value:
                print(f"step: {step['kind']} {step['material_id']} -> {step['status']}")
        elif key == "issues":
            for issue in value:
                print(f"issue: {issue}")
        else:
            print(f"{key}: {value}")
