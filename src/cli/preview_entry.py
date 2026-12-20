"""make-preview-entry / import-viewing-notes."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from src.integrations.render.still_frame import cut_still, probe_duration
from src.pipeline.preview_entry import EntryError, export_entry, export_multicam_entry, import_notes, make_entry


def _emit(result: Any) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _fail(prog: str, exc: EntryError) -> int:
    _emit({"ok": False, "code": exc.code, "error": str(exc)})
    print(f"{prog}: {exc}", file=sys.stderr)
    return 2


def run_make(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="make-preview-entry",
        description="Title + real-frame thumbnail for the current output, as a new entry version with a viewing page (the render itself is unchanged).",
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--frame-time", type=float, help="output seconds of the thumbnail frame (default: a third of the way in)")
    parser.add_argument("--made-by", required=True)
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    try:
        _emit({"ok": True, "entry": make_entry(episode_dir=args.episode_dir, base_dir=args.base_dir, title=args.title, made_by=args.made_by, frame_time=args.frame_time,
                                                   cut_still=cut_still, probe_duration=probe_duration)})
    except EntryError as exc:
        return _fail("make-preview-entry", exc)
    return 0


def run_import(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="import-viewing-notes",
        description="Attach the notes saved from an entry's viewing page; each marked moment is mapped to its use id and source time.",
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--notes", required=True, help="the JSON the viewing page saved")
    parser.add_argument("--viewer", required=True, help="who watched, e.g. user:shimoyu or a first-time viewer")
    parser.add_argument("--setting", default="", help="e.g. phone landscape, sound on, 1x, no pause")
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    try:
        _emit({"ok": True, "viewing": import_notes(episode_dir=args.episode_dir, base_dir=args.base_dir, notes_path=args.notes, viewer=args.viewer, setting=args.setting)})
    except EntryError as exc:
        return _fail("import-viewing-notes", exc)
    return 0


def run_export(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="export-preview-entry",
        description="Copy an episode entry or ED-14 multicam artifact's viewing page, thumbnail and render to a folder (e.g. shared/reviews/<id>) that opens on a phone.",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--episode-dir")
    mode.add_argument("--multicam-artifact", help="ED-14 build-multicam-director output folder")
    parser.add_argument("--entry-id")
    parser.add_argument("--title", help="override title when exporting --multicam-artifact")
    parser.add_argument("--frame-time", type=float, help="thumbnail frame output seconds when exporting --multicam-artifact")
    parser.add_argument("--dest-dir", required=True)
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    if args.multicam_artifact is not None:
        if args.entry_id is not None:
            parser.error("--entry-id requires --episode-dir")
        try:
            _emit({
                "ok": True,
                "export": export_multicam_entry(
                    artifact_dir=args.multicam_artifact,
                    dest_dir=args.dest_dir,
                    cut_still=cut_still,
                    probe_duration=probe_duration,
                    title=args.title,
                    frame_time=args.frame_time,
                ),
            })
        except EntryError as exc:
            return _fail("export-preview-entry", exc)
        return 0
    if args.entry_id is None:
        parser.error("--entry-id is required with --episode-dir")
    if args.title is not None or args.frame_time is not None:
        parser.error("--title and --frame-time require --multicam-artifact")
    try:
        _emit({"ok": True, "export": export_entry(episode_dir=args.episode_dir, base_dir=args.base_dir, entry_id=args.entry_id, dest_dir=args.dest_dir)})
    except EntryError as exc:
        return _fail("export-preview-entry", exc)
    return 0
