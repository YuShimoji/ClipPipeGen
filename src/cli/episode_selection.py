"""adopt-episode-media / reselect-episode-version / render-selected-output / selection-status /
edit-episode-uses / use-timeline-status."""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path
from typing import Any

from src.pipeline.episode_selection import (
    SelectionError,
    adopt_media,
    build_selection_status,
    build_use_timeline_status,
    render_selected_output,
    reselect_version,
    revise_uses,
    selection_subtitles,
)


def _emit(result: dict[str, Any]) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _fail(prog: str, exc: SelectionError) -> int:
    _emit({"ok": False, "code": exc.code, "error": str(exc)})
    print(f"{prog}: {exc}", file=sys.stderr)
    return 2


def _align_retake(base: Path, original: dict, replacement: dict) -> dict:
    """Check paired fetch receipts and measure the offset on decoded audio."""
    import math
    import statistics
    from src.integrations.asset_fetch import locate_clip
    from src.integrations.asset_fetch.sections import parse_section
    from src.integrations.render.still_frame import probe_duration

    def section(pair):
        video = base / pair["video"]["path"]
        for role in ("video", "audio"):
            item = pair[role]
            path = base / item["path"]
            receipt = json.loads(path.with_name("fetch_receipt.json").read_text(encoding="utf-8"))
            if receipt["sha256"] != item["sha256"] or receipt["material_id"] != item["material_id"]:
                raise SelectionError("invalid_receipt", f"unverified {role} receipt")
            if role == "video":
                bounds = parse_section(receipt["input"]["download_section"].removeprefix("*"))
            elif (base / receipt["input"]["local_path"]).resolve() != video.resolve():
                raise SelectionError("invalid_receipt", "extract audio from the matching video")
        return bounds

    try:
        old, new = section(original), section(replacement)
        if not (new[0] <= old[0] and old[1] <= new[1] and new != old):
            raise SelectionError("insufficient_range", "request a wider section of the same stream")
        durations = [probe_duration(base / replacement[r]["path"]) for r in ("video", "audio")]
        if not all(d and math.isfinite(d) and d > 0 for d in durations):
            raise SelectionError("range_unknown", "cannot verify retake duration")
        frame = 0.02
        a, b = [locate_clip.envelope(base / pair["audio"]["path"], frame_sec=frame)
                for pair in (original, replacement)]
        if min(len(a), len(b)) < 200:
            raise SelectionError("alignment_failed", "too little overlap")
        match = locate_clip.locate(a, b, frame_sec=frame, window_sec=min(20, len(a) * frame / 3))
    except SelectionError:
        raise
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SelectionError("alignment_failed", f"check fetch receipts and audio: {exc}") from exc
    hits = [w for w in match["windows"] if w["found"]]
    shifts = [round(w["stream_start"] - w["clip_start"], 3) for w in hits]
    if (len(hits) < 2 or hits[0]["clip_start"] > len(a) * frame / 3
            or hits[-1]["clip_start"] + hits[-1]["length"] < len(a) * frame * 2 / 3
            or max(shifts) - min(shifts) > 0.04):
        raise SelectionError("alignment_failed", "missing or inconsistent audio matches across the overlap")
    shift = round(statistics.median(shifts), 3)
    expected = old[0] - new[0]
    # Stream-copy seeks may start on the preceding keyframe. Reject unrelated peaks.
    if abs(shift - expected) > 10 or (expected > 0 and shift <= 0):
        raise SelectionError("alignment_failed", "audio offset conflicts with requested sections")
    return {"original_section": list(old), "replacement_section": list(new),
            "shift_seconds": shift, "requested_shift_seconds": expected,
            "duration": min(durations), "windows": hits}


def run_adopt(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="adopt-episode-media",
        description=(
            "Adopt one source video and one source audio from the material ledger as the "
            "episode's current selection version. Registering material alone never changes "
            "the adoption. --dry-run prints the impact (which output leaves 'current') only."
        ),
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--video-material-id", required=True)
    parser.add_argument("--audio-material-id", required=True)
    parser.add_argument("--adopted-by", required=True)
    parser.add_argument("--align-retake", action="store_true", help="Match a wider section by audio and carry edits forward")
    parser.add_argument("--reason", default="")
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = adopt_media(
            episode_dir=args.episode_dir,
            base_dir=args.base_dir,
            video_material_id=args.video_material_id,
            audio_material_id=args.audio_material_id,
            adopted_by=args.adopted_by,
            align_retake=_align_retake if args.align_retake else None,
            reason=args.reason,
            dry_run=args.dry_run,
        )
    except SelectionError as exc:
        return _fail("adopt-episode-media", exc)
    _emit({"ok": True, "state": "dry_run" if args.dry_run else "adopted", **result})
    return 0


def run_reselect(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="reselect-episode-version",
        description="Branch a new current selection version from an earlier one (history is kept as is).",
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--version-id", required=True)
    parser.add_argument("--selected-by", required=True)
    parser.add_argument("--reason", default="")
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = reselect_version(
            episode_dir=args.episode_dir,
            base_dir=args.base_dir,
            version_id=args.version_id,
            selected_by=args.selected_by,
            reason=args.reason,
            dry_run=args.dry_run,
        )
    except SelectionError as exc:
        return _fail("reselect-episode-version", exc)
    _emit({"ok": True, "state": "dry_run" if args.dry_run else "reselected", **result})
    return 0


def run_render(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="render-selected-output",
        description=(
            "Render a diagnostic or production video from the current adoption and bind it "
            "to the pinned input. Cancelled or failed renders are quarantined under "
            "renders/_interrupted and never become the current output."
        ),
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--output-id", required=True)
    parser.add_argument("--duration-sec", type=float, default=10.0)
    parser.add_argument("--burn-in-subtitles", choices=("off", "diagnostic", "srt"), default="off")
    parser.add_argument(
        "--mode",
        choices=("auto", "tiny", "uses", "production"),
        default="auto",
        help=(
            "uses: render every use's source range back to back (subtitles mapped across cuts). "
            "production: render all explicit uses with production_subtitle_v1 and OUT-15 encoding. "
            "tiny: the unit-1 diagnostic render from the start. auto: uses when every use has an "
            "explicit range, tiny otherwise."
        ),
    )
    parser.add_argument(
        "--audio-from",
        choices=("auto", "adopted", "video"),
        default="auto",
        help=(
            "uses and production modes. video: the source video's own audio track (full quality). adopted: the adopted "
            "source audio (often a 16 kHz recognition WAV). auto: video when it has an audio track."
        ),
    )
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    ep_dir = Path(args.episode_dir)
    base = Path(args.base_dir).resolve()

    def render(pinned: dict[str, Any], output_id: str) -> int:
        explicit = all(u.get("source_range") is not None for u in pinned.get("uses") or [])
        mode = args.mode if args.mode != "auto" else ("uses" if explicit else "tiny")
        if mode == "production":
            try:
                return _render_uses(pinned, output_id)
            except (Exception, KeyboardInterrupt) as exc:
                # Return control to render_selected_output for immediate quarantine.
                problem = f"{type(exc).__name__}: {exc}"
                print(problem, file=sys.stderr)
                (base / ep_dir / "renders" / output_id / "render_receipt.json").write_text(
                    json.dumps({"status": "failed", "problems": [problem]}), encoding="utf-8"
                )
                return 1
        if mode == "uses":
            return _render_uses(pinned, output_id)
        from . import render_tiny_proof

        # Keep stdout for this command's own JSON; the render log goes to stderr.
        with contextlib.redirect_stdout(sys.stderr):
            return render_tiny_proof.run(
                [
                    "--episode-id", ep_dir.name,
                    "--root", str(ep_dir.parent),
                    "--source-video-material-id", pinned["media"]["video"]["material_id"],
                    "--source-audio-material-id", pinned["media"]["audio"]["material_id"],
                    "--edit-pack-path", str(ep_dir / "edit_pack.json"),
                    "--output-id", output_id,
                    "--duration-sec", str(args.duration_sec),
                    "--burn-in-subtitles", args.burn_in_subtitles,
                ]
            )

    def _render_uses(pinned: dict[str, Any], output_id: str) -> int:
        from src.integrations.render import use_timeline_render
        from src.pipeline import use_timeline

        abs_ep = ep_dir if ep_dir.is_absolute() else base / ep_dir
        render_dir = abs_ep / "renders" / output_id
        try:
            timeline = use_timeline.build_timeline(pinned["uses"])
        except use_timeline.TimelineError as exc:
            (render_dir / "render_receipt.json").write_text(
                json.dumps({"status": "failed", "problems": [str(exc)]}), encoding="utf-8"
            )
            return 2
        pack_path = abs_ep / "edit_pack.json"
        pack = json.loads(pack_path.read_text(encoding="utf-8")) if pack_path.is_file() else {}
        subs = [x for x in pack.get("subtitles") or [] if isinstance(x, dict) and "start_seconds" in x and "end_seconds" in x]
        if args.mode == "production" and len(subs) != len(pack.get("subtitles") or []):
            raise ValueError("edit_pack contains subtitles without timing")
        mapped = selection_subtitles(pinned, timeline, subs)
        burn = "srt" if args.burn_in_subtitles in ("srt", "diagnostic") else "off"
        video_path = base / pinned["media"]["video"]["path"]
        audio_from = args.audio_from
        if audio_from == "auto":
            audio_from = "video" if use_timeline_render.video_has_audio(video_path) else "adopted"
        if args.mode == "production":
            from src.integrations.render import production_render

            return production_render.render_selected_uses(
                root=base, render_dir=render_dir, media=pinned["media"], timeline=timeline,
                mapped=mapped, audio_from=audio_from,
            )
        return use_timeline_render.render_uses(
            audio_from=audio_from,
            video_path=base / pinned["media"]["video"]["path"],
            audio_path=base / pinned["media"]["audio"]["path"],
            media=pinned["media"],
            uses=pinned["uses"],
            timeline=timeline,
            subtitles=mapped,
            render_dir=render_dir,
            burn_in=burn,
        )

    try:
        result = render_selected_output(
            episode_dir=args.episode_dir, base_dir=args.base_dir, output_id=args.output_id, render_fn=render
        )
    except SelectionError as exc:
        return _fail("render-selected-output", exc)
    _emit({"ok": result["bound"], **result})
    return 0 if result["bound"] else 1


def run_status(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="selection-status",
        description="Readback of adopted media → use → current output → review target, with history.",
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--deep", action="store_true", help="re-hash adopted media instead of the size+mtime shortcut")
    args = parser.parse_args(argv)
    base = Path(args.base_dir).resolve()
    ep_dir = Path(args.episode_dir)
    ep_dir = ep_dir if ep_dir.is_absolute() else base / ep_dir
    _emit(build_selection_status(ep_dir, base, deep=args.deep))
    return 0


def run_edit_uses(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="edit-episode-uses",
        description=(
            "Apply one interval edit to the current uses as a new selection version: set a use's "
            "source range (trim / extend head or tail), cut an interior gap (splits the use; the "
            "later part gets a new use id), or restore a cut gap. --dry-run prints the impact only."
        ),
    )
    parser.add_argument("--episode-dir", required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--apply-plan", metavar="JSON", help="clippipegen.edit_plan.v1 file relative to --base-dir (media_sha256 contains video and audio)")
    group.add_argument("--set-range", nargs=3, metavar=("USE_ID", "START", "END"))
    group.add_argument("--cut-gap", nargs=3, metavar=("USE_ID", "START", "END"))
    group.add_argument("--restore-gap", metavar="GAP_ID")
    group.add_argument("--op", choices=("set-range", "cut-gap", "restore-gap"), help="same edits as single flags (used by the GUI)")
    parser.add_argument("--use-id")
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--gap-id")
    parser.add_argument("--edited-by", required=True)
    parser.add_argument("--reason", default="")
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.op == "restore-gap":
        if not args.gap_id:
            parser.error("--op restore-gap needs --gap-id")
        args.restore_gap = args.gap_id
    elif args.op:
        if not (args.use_id and args.start and args.end):
            parser.error(f"--op {args.op} needs --use-id, --start and --end")
        triple = [args.use_id, args.start, args.end]
        args.set_range, args.cut_gap = (triple, None) if args.op == "set-range" else (None, triple)
    probe = None
    if args.apply_plan is not None:
        from src.integrations.render.still_frame import probe_duration

        probe = probe_duration
        try:
            plan = json.loads((Path(args.base_dir) / args.apply_plan).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            return _fail("edit-episode-uses", SelectionError("bad_plan", str(exc)))
        edit: dict[str, Any] = {"op": "apply_plan", "plan": plan}
    elif args.restore_gap:
        edit = {"op": "restore_gap", "gap_id": args.restore_gap}
    else:
        op, (use_id, start, end) = ("set_range", args.set_range) if args.set_range else ("cut_gap", args.cut_gap)
        try:
            edit = {"op": op, "use_id": use_id, "start": float(start), "end": float(end)}
        except ValueError:
            parser.error("START and END must be seconds on the source timeline")
    try:
        result = revise_uses(
            episode_dir=args.episode_dir,
            base_dir=args.base_dir,
            edit=edit,
            edited_by=args.edited_by,
            probe_duration=probe,
            reason=args.reason,
            dry_run=args.dry_run,
        )
    except SelectionError as exc:
        return _fail("edit-episode-uses", exc)
    _emit({"ok": True, "state": "dry_run" if args.dry_run else "edited", **result})
    return 0


def run_timeline_status(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="use-timeline-status",
        description=(
            "Current uses -> output timeline, excluded gaps, and edit_pack subtitles placed on every "
            "use they touch (split / partially excluded / excluded), with cues near a cut to listen to."
        ),
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    base = Path(args.base_dir).resolve()
    ep_dir = Path(args.episode_dir)
    ep_dir = ep_dir if ep_dir.is_absolute() else base / ep_dir
    try:
        _emit(build_use_timeline_status(ep_dir, base))
    except SelectionError as exc:
        return _fail("use-timeline-status", exc)
    return 0


def run_replay(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="replay-selected-output",
        description=(
            "Render a bound output again from the recipe saved beside it (adopted media SHA-256, "
            "uses, subtitle segments and burn-in font identities) into replays/, and compare: identical_bytes / same_picture / "
            "differs / cannot_replay. Changes no selection, output or decision."
        ),
    )
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--output-id", required=True)
    parser.add_argument("--base-dir", default=".")
    args = parser.parse_args(argv)
    from datetime import datetime, timezone

    from src.integrations.render import use_timeline_render
    from src.pipeline.episode_selection import load_selection

    base = Path(args.base_dir).resolve()
    ep_dir = Path(args.episode_dir)
    ep_dir = ep_dir if ep_dir.is_absolute() else base / ep_dir
    try:
        doc = load_selection(ep_dir)
    except SelectionError as exc:
        return _fail("replay-selected-output", exc)
    output = next((o for o in (doc or {}).get("outputs") or [] if o.get("output_id") == args.output_id), None)
    if output is None:
        return _fail("replay-selected-output", SelectionError("unknown_output", f"no bound output {args.output_id}"))
    render_dir = (base / output["path"]).parent
    recipe = render_dir / use_timeline_render.RECIPE_FILENAME
    if not recipe.is_file():
        _emit({"ok": False, "verdict": "cannot_replay", "reason": "this output has no recipe.json (rendered in tiny mode or before recipes were kept)"})
        return 1
    receipt_path = render_dir / "render_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8")) if receipt_path.is_file() else None
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")
    out_dir = ep_dir / "replays" / f"{args.output_id}__{stamp}"
    with contextlib.redirect_stdout(sys.stderr):
        result = use_timeline_render.replay(recipe, base=base, out_dir=out_dir, original_receipt=receipt)
    ok = result["verdict"] in ("identical_bytes", "same_picture")
    _emit({"ok": ok, "output_id": args.output_id, **result})
    return 0 if ok else 1


def run_propose_plan(argv: list[str]) -> int:
    from src.integrations.render.still_frame import probe_duration
    from src.pipeline.edit_plan import write_plan

    parser = argparse.ArgumentParser(prog="propose-edit-plan", description="Save one subtitle-based proposal without changing the selection.")
    parser.add_argument("--episode-dir", required=True)
    parser.add_argument("--base-dir", default=".")
    parser.add_argument("--candidate", type=int, default=1, help="ranked candidate to lay out (1 = top)")
    args = parser.parse_args(argv)
    try:
        base = Path(args.base_dir).resolve()
        path, plan = write_plan(base / args.episode_dir, base_dir=base, probe_duration=probe_duration, choose=args.candidate)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return _fail(parser.prog, SelectionError("bad_plan_input", str(exc)))
    _emit({"ok": True, "path": str(path), "event": plan["event"],
           "missing_roles": plan["missing_roles"], "candidates": len(plan["candidates"]),
           "insufficient_evidence": plan.get("insufficient_evidence")})
    return 0
