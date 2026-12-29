"""make-episode: from a source URL (or local file) to a reviewable full render in one run.

Runs, in order, the same commands a person would run in the GUI:

  init-episode / init-edit-pack (when missing)
  fetch-source-video   (yt-dlp with --section, or a local file)
  update-rights-manifest (fill missing source facts from the URL, best effort)
  fetch-source-audio   (from the fetched video, no second download)
  adopt-episode-media
  transcribe-audio     (whisper.cpp by default)
  generate-subtitles   (edit_pack.subtitles[] drafts)
  edit-episode-uses    (use_001 = the whole fetched range unless --start/--end)
  render-selected-output --mode uses (subtitles burned in, video's own audio)
  judge-output         (measured criteria give the verdict the work proceeds on)
  request-review       (that verdict as provisional, so nothing waits on the person)
  push-episode + review copy on the shared folder (when a shared root is set)

Each step's exit code and output land in ``episodes/<id>/runs/make_<stamp>.json``.
A step that fails stops the run there with the reason; a step whose input is
already present is skipped (re-running continues where it stopped). Nothing
here approves rights, editorial acceptance, production or publishing.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from src.cli import update_rights_manifest
from src.integrations.asset_fetch import yt_dlp_video
from src.integrations.stt import whisper_assets
from src.pipeline import episode_sync


def _call(main: Callable[[list[str]], int], argv: list[str]) -> tuple[int, Any, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = main(argv)
        except SystemExit as exc:  # argparse errors
            code = int(exc.code or 2)
    text = out.getvalue()
    try:
        payload: Any = json.loads(text)
    except ValueError:
        payload = text.strip()[-2000:]
    return code, payload, err.getvalue().strip()[-2000:]


def _previous_source_url(ep: Path) -> str | None:
    for log in sorted(ep.glob("runs/make_*.json"), reverse=True):
        try:
            steps = json.loads(log.read_text(encoding="utf-8"))["steps"]
            for step in steps:
                if step["step"] == "fetch-source-video" and step.get("exit_code") == 0:
                    args = step["argv"]
                    return args[args.index("--source-url") + 1] if "--source-url" in args else None
        except (OSError, ValueError, KeyError, IndexError, TypeError):
            continue
    return None


def _fill_source(ep: Path, url: str | None, *, registered: bool) -> dict[str, Any]:
    """Use only explicitly supplied source facts. CR-03's bulk import also changes VOD flags."""
    name = "update-rights-manifest"
    path = ep / "rights_manifest.json"
    flags = {"url": "--source-url", "title": "--source-title", "channel": "--channel", "channel_id": "--channel-id"}
    try:
        source = json.loads(path.read_text(encoding="utf-8")).get("source_video", {})
        missing = [key for key in flags if source.get(key) in (None, "")]
        if not missing:
            return {"step": name, "skipped": "source_video complete"}
        if not url or not re.match(r"^https?://", url):
            return {"step": name, "skipped": "no source URL supplied", "missing": missing}
        previous = _previous_source_url(ep) if registered else None
        for known in (source.get("url"), previous):
            if known and known != url:
                old, new = _VIDEO_ID.search(known), _VIDEO_ID.search(url)
                if not (old and new and old[1] == new[1]):
                    return {"step": name, "skipped": "source URL conflicts with existing record", "missing": missing}

        values = {"url": url}
        reason = "fields absent from yt-dlp metadata"
        if any(key != "url" for key in missing):
            try:
                values.update(update_rights_manifest.source_video_from_info_json(yt_dlp_video.source_info(url)))
            except yt_dlp_video.YtDlpVideoError as exc:
                reason = str(exc)
        args = [f"{flags[key]}={values[key]}" for key in missing if values.get(key)]
        if not args:
            return {"step": name, "skipped": reason, "missing": missing}
        code, output, err = _call(update_rights_manifest.run, ["--rights-manifest", str(path), *args])
        result = {"step": name, "exit_code": code, "output": output, "stderr": err}
        remaining = [key for key in missing if code or not values.get(key)]
        if remaining:
            result.update(missing=remaining, reason=err or reason)
        return result
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return {"step": name, "skipped": f"cannot update source_video ({type(exc).__name__})"}


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="make-episode", description=__doc__.split("\n\n")[0])
    parser.add_argument("--episode-id", required=True)
    parser.add_argument("--root", default="episodes", help="episodes folder (default: episodes)")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--source-url")
    src.add_argument("--source-path")
    parser.add_argument("--section", help="part of the source to fetch, e.g. 1:23:00-1:26:30 (URL only)")
    parser.add_argument("--registered-by", required=True)
    parser.add_argument("--engine", choices=("whisper-cpp", "vosk", "fake"), default="whisper-cpp")
    parser.add_argument("--model", help="ggml model (default: the pinned large-v3-turbo, fetched once with SHA-256 check)")
    parser.add_argument("--vad-model", help="silero VAD model (default: the pinned v6.2.0, fetched once)")
    parser.add_argument("--fixture-segments", help="fake engine only")
    parser.add_argument("--start", type=float, help="use range start on the fetched media (default: 0)")
    parser.add_argument("--end", type=float, help="use range end (default: the fetched media's duration)")
    parser.add_argument("--output-id", default=None)
    parser.add_argument("--burn-in-subtitles", choices=("diagnostic", "off"), default="diagnostic")
    parser.add_argument("--provisional", default="auto", help="verdict the work proceeds on; auto = judge-output by measured criteria (person 2026-12-20: the person's verdict is not a condition to proceed)")
    parser.add_argument("--reference-decision", help="trace-clip-source decision.json whose scenes judge-output measures the render against")
    parser.add_argument("--shared-root", help="shared (Drive) folder; default CLIPPIPEGEN_SHARED_ROOT; skipped when neither is set")
    args = parser.parse_args(argv)

    from src.cli import main as cli

    commands = cli.SUBCOMMANDS
    root = Path(args.root)
    ep_dir = root / args.episode_id
    epd = ep_dir.as_posix()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output_id = args.output_id or f"full_{stamp}"
    log: dict[str, Any] = {"schema_version": "clippipegen.make_episode.v1", "episode_id": args.episode_id, "started_at": stamp, "steps": []}
    video_id, audio_id = f"src_video_{args.episode_id}", f"src_audio_{args.episode_id}"

    def step(name: str, argv_: list[str], *, ok_codes: tuple[int, ...] = (0,)) -> Any:
        if name in _PROGRESS:  # stdout stays one JSON document
            print(_PROGRESS[name], file=sys.stderr, flush=True)
        code, payload, err = _call(commands[argv_[0]], argv_[1:])
        log["steps"].append({"step": name, "argv": argv_, "exit_code": code, "output": payload, "stderr": err})
        if code not in ok_codes:
            raise _Stop(name, err or (payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)[:500]))
        return payload

    def skip(name: str, why: str) -> None:
        log["steps"].append({"step": name, "skipped": why})

    ledger = lambda: json.loads((ep_dir / "material_ledger.json").read_text(encoding="utf-8")) if (ep_dir / "material_ledger.json").is_file() else {"materials": []}  # noqa: E731
    has_material = lambda mid: any(m.get("id") == mid for m in ledger().get("materials") or [])  # noqa: E731
    material_path = lambda mid: next(m["file_path"] for m in ledger()["materials"] if m.get("id") == mid)  # noqa: E731

    try:
        if (ep_dir / "rights_manifest.json").is_file():
            skip("init-episode", "rights_manifest.json exists")
        else:
            step("init-episode", ["init-episode", "--episode-id", args.episode_id, "--root", str(root)])
        if (ep_dir / "edit_pack.json").is_file():
            skip("init-edit-pack", "edit_pack.json exists")
        else:
            step("init-edit-pack", ["init-edit-pack", "--episode-id", args.episode_id, "--root", str(root)])

        registered = has_material(video_id)
        if registered:
            skip("fetch-source-video", f"{video_id} already registered")
        else:
            fetch = ["fetch-source-video", "--episode-id", args.episode_id, "--root", str(root), "--material-id", video_id, "--registered-by", args.registered_by]
            if args.source_url:
                fetch += ["--mode", "yt-dlp-video", "--source-url", args.source_url] + (["--section", args.section] if args.section else [])
            else:
                fetch += ["--mode", "local-media-video", "--source-path", args.source_path]
            step("fetch-source-video", fetch)
        log["steps"].append(_fill_source(ep_dir, args.source_url, registered=registered))
        if has_material(audio_id):
            skip("fetch-source-audio", f"{audio_id} already registered")
        else:
            step("fetch-source-audio", ["fetch-source-audio", "--episode-id", args.episode_id, "--root", str(root), "--mode", "local-media-audio",
                                        "--local-media", material_path(video_id), "--material-id", audio_id, "--registered-by", args.registered_by])

        step("adopt-episode-media", ["adopt-episode-media", "--episode-dir", epd, "--video-material-id", video_id, "--audio-material-id", audio_id,
                                     "--adopted-by", args.registered_by, "--reason", "make-episode"], ok_codes=(0, 2))

        if (ep_dir / "transcript.json").is_file():
            skip("transcribe-audio", "transcript.json exists")
        else:
            if args.engine == "whisper-cpp" and not (args.model and args.vad_model):
                try:
                    assets = whisper_assets.ensure(model=args.model, vad_model=args.vad_model)
                except (whisper_assets.AssetError, OSError) as exc:
                    raise _Stop("fetch-whisper-assets", str(exc)) from exc
                log["steps"].append({"step": "fetch-whisper-assets", "exit_code": 0, "output": assets})
                args.model, args.vad_model = assets["model"], assets["vad_model"]
            tr = ["transcribe-audio", "--episode-id", args.episode_id, "--source-audio", material_path(audio_id), "--output", f"{epd}/transcript.json",
                  "--engine", args.engine, "--material-ledger", f"{epd}/material_ledger.json", "--material-id", audio_id, "--format", "json"]
            for flag, value in (("--model", args.model), ("--vad-model", args.vad_model), ("--fixture-segments", args.fixture_segments)):
                if value:
                    tr += [flag, value]
            step("transcribe-audio", tr)
        step("generate-subtitles", ["generate-subtitles", "--transcript", f"{epd}/transcript.json", "--edit-pack", f"{epd}/edit_pack.json", "--replace-auto", "--format", "json"])

        start = args.start or 0.0
        end = args.end or _duration(Path(material_path(video_id)))
        step("edit-episode-uses", ["edit-episode-uses", "--episode-dir", epd, "--op", "set-range", "--use-id", "use_001", "--start", str(start), "--end", str(end),
                                   "--edited-by", args.registered_by, "--reason", "make-episode: whole fetched range"], ok_codes=(0, 2))
        rendered = step("render-selected-output", ["render-selected-output", "--episode-dir", epd, "--output-id", output_id, "--mode", "uses",
                                                   "--burn-in-subtitles", args.burn_in_subtitles])
        video_out = rendered["output"]["path"]

        provisional, provisional_reason = args.provisional, ""
        if provisional == "auto":
            judged = step("judge-output", judge_argv(epd, output_id, args.reference_decision, args.source_url))
            provisional, provisional_reason = judged["verdict"], f"judge-output: {judged['reason']}"
            log["judgment"] = {"verdict": judged["verdict"], "reason": judged["reason"], "path": judged.get("path")}
        req = step("request-review", ["request-review", "--episode-dir", epd, "--subject", video_out, "--question", "全編を見て、このまま進めてよいか",
                                      "--kind", "production_render", "--options", "accept,reject", "--provisional", provisional, "--provisional-reason", provisional_reason,
                                      "--blocks", "次の改稿", "--opened-by", args.registered_by])
        shared = args.shared_root or episode_sync.os.environ.get(episode_sync.ENV_ROOT)
        if shared:
            shared_root = episode_sync.shared_root(shared)
            review_dir = shared_root / "reviews" / args.episode_id
            review_dir.mkdir(parents=True, exist_ok=True)
            copy = review_dir / f"{output_id}.mp4"
            shutil.copyfile(video_out, copy)
            step("attach-review-copy", ["attach-review-copy", "--episode-dir", epd, "--request-id", req["request"]["request_id"], "--copy-path", str(copy),
                                        "--drive-locator", f"video-generation/ClipPipeGen/shared/reviews/{args.episode_id}/{output_id}.mp4"])
            step("push-episode", ["push-episode", "--episode-dir", epd, "--shared-root", str(shared_root)])
        else:
            skip("share", "no shared root: the review request stays void until a Drive copy is attached")
        log["state"] = "done"
        log["output"] = video_out
    except _Stop as stop:
        log["state"] = "stopped"
        log["stopped_at"] = stop.step
        log["reason"] = stop.reason
    except episode_sync.SyncError as exc:
        log["state"] = "stopped"
        log["stopped_at"] = "share"
        log["reason"] = str(exc)
    runs = ep_dir / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"make_{stamp}.json").write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    summary = {k: log.get(k) for k in ("state", "episode_id", "output", "judgment", "stopped_at", "reason")}
    summary["steps"] = [{"step": s["step"], **({"skipped": s["skipped"]} if "skipped" in s else {"exit_code": s["exit_code"]})} for s in log["steps"]]
    summary["log"] = (runs / f"make_{stamp}.json").as_posix()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if log["state"] == "done" else 1


_VIDEO_ID = re.compile(r"(?:[?&]v=|youtu\.be/|/live/|/shorts/)([A-Za-z0-9_-]{11})")


_PROGRESS = {
    "fetch-source-video": "映像を取得しています…",
    "fetch-source-audio": "音声を取り出しています…",
    "transcribe-audio": "文字起こしをしています…（長さに応じて数分）",
    "generate-subtitles": "字幕の下書きを作っています…",
    "render-selected-output": "字幕つきの動画を書き出しています…",
    "judge-output": "出力を測っています…",
    "push-episode": "共有フォルダへ送っています…",
}


def judge_argv(epd: str, output_id: str, reference: str | None, source_url: str | None) -> list[str]:
    """judge-output runs before this run's log is written, so the stream id is passed in, not read back from runs/."""
    argv = ["judge-output", "--episode-dir", epd, "--output-id", output_id]
    if reference:
        argv += ["--reference-decision", reference]
    m = _VIDEO_ID.search(source_url or "")
    if m:
        argv += ["--source-video-id", m.group(1)]
    return argv


class _Stop(Exception):
    def __init__(self, step: str, reason: str) -> None:
        super().__init__(reason)
        self.step = step
        self.reason = reason


def _duration(path: Path) -> float:
    import subprocess

    ffprobe = shutil.which("ffprobe") or "ffprobe"
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return round(float(out.stdout.strip()), 3)
