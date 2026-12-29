"""Editor-facing readback for the Episode tab: edit plans, viewing entries and the next step.

``pipeline`` lists every stage up to the upload receipt and ``next_action`` starts from the
rights lane. Neither tells an editor what to do next on the clip itself, so this module orders
the same facts by editing work. It reads files only, approves nothing, and rights never block it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .episode_selection import SelectionError, load_selection
from .preview_entry import ENTRIES, FINDINGS

PLAN_DIR = "edit_plans"


def _read(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _edited(ep_dir: Path) -> bool:
    """True when the current media has a deliberate edit, not only the whole fetched range."""
    try:
        doc = load_selection(ep_dir) or {}
    except SelectionError:
        return False
    versions = {v["version_id"]: v for v in doc.get("versions") or []}
    version = versions.get(doc.get("current_version"))
    seen = set()
    while version and version["version_id"] not in seen:
        seen.add(version["version_id"])
        edit = version.get("edit") or {}
        if edit.get("op") in ("apply_plan", "cut_gap") or (edit.get("op") == "set_range" and edit.get("before")):
            return True
        version = versions.get(version.get("branched_from") or version.get("parent"))
    return False


def latest_plan(ep_dir: Path, base: Path, selection: dict[str, Any]) -> dict[str, Any] | None:
    """The newest saved plan with its cue texts, and whether it can still be applied."""
    paths = sorted((ep_dir / PLAN_DIR).glob("*.json"), key=lambda p: (p.stat().st_mtime_ns, p.name))
    if not paths:
        return None
    path = paths[-1]
    plan = _read(path)
    shown = {"path": path.relative_to(base).as_posix() if path.is_relative_to(base) else path.as_posix()}
    if plan.get("schema_version") != "clippipegen.edit_plan.v1":
        return {**shown, "state": "invalid", "reason": "編集案を読めません。作り直してください。"}
    texts = {s.get("id"): s.get("text") or "" for s in _read(ep_dir / "edit_pack.json").get("subtitles") or [] if isinstance(s, dict)}

    def view(item):
        ids = item.get("subtitle_ids") or []
        return {**item, "texts": [texts.get(i, "") for i in ids]}

    current = selection.get("current_version") or {}
    media = {role: (current.get("media") or {}).get(role, {}).get("sha256") for role in ("video", "audio")}
    if not plan.get("segments"):
        state, reason = "empty", plan.get("insufficient_evidence") or "場面を選べませんでした。"
    elif ((current.get("edit") or {}).get("plan") or {}).get("plan_id") == plan.get("plan_id"):
        state, reason = "applied", "いまの版に採用済みです。"
    elif plan.get("base_version_id") != current.get("version_id"):
        state, reason = "stale", f"{plan.get('base_version_id')} をもとにした案です。いまの版から作り直してください。"
    elif plan.get("media_sha256") != media:
        state, reason = "stale", "採用中の素材と違う素材の案です。作り直してください。"
    else:
        state, reason = "ready", "まだ採用していません。"
    return {
        **shown, "state": state, "reason": reason, "plan_id": plan.get("plan_id"),
        "base_version_id": plan.get("base_version_id"), "event": plan.get("event") or "",
        "segments": [view(s) for s in plan.get("segments") or []],
        "excluded": [view(s) for s in plan.get("excluded") or []],
        "missing_roles": plan.get("missing_roles") or [],
        "candidates": [view(c) for c in plan.get("candidates") or []],
    }


def _entries(ep_dir: Path, current: dict[str, Any]) -> list[dict[str, Any]]:
    viewings = _read(ep_dir / FINDINGS).get("viewings") or []
    return [
        {"entry_id": e.get("entry_id"), "title": e.get("title"), "page": e.get("page"), "output_id": e.get("output_id"),
         "current": bool(current) and e.get("output_sha256") == current.get("sha256"),
         "viewings": [v for v in viewings if v.get("entry_id") == e.get("entry_id")]}
        for e in reversed(_read(ep_dir / ENTRIES).get("entries") or [])
    ]


def _source(ep_dir: Path, base: Path, video: dict[str, Any]) -> dict[str, Any]:
    """URL and section of the adopted video, so a retake does not need them typed again."""
    receipt = _read(base / Path(video["path"]).with_name("fetch_receipt.json")) if video.get("path") else {}
    section = str((receipt.get("input") or {}).get("download_section") or "").removeprefix("*")
    return {"url": (_read(ep_dir / "rights_manifest.json").get("source_video") or {}).get("url") or "", "section": section}


def _is_production(base: Path, output: dict[str, Any]) -> bool:
    return bool(output) and (base / output["path"]).with_name("production_render_receipt.json").is_file()


def build_editor_flow(ep_dir: Path, base: Path, status: dict[str, Any]) -> dict[str, Any]:
    base = base.resolve()
    ep_dir = ep_dir.resolve()
    selection = status.get("selection") or {}
    version = selection.get("current_version") or {}
    output = selection.get("current_output") or {}
    plan = latest_plan(ep_dir, base, selection)
    entries = _entries(ep_dir, output)
    adopted = bool(version) and selection.get("state") != "blocked"
    waiting = {m.get("kind") for m in selection.get("unadopted_materials") or []}
    has_pack = bool(status["artifacts"]["edit_pack"]["exists"])
    subtitles = (status.get("editing") or {}).get("subtitles_count") or 0
    draft = next((s["state"] for s in (status.get("pipeline") or {}).get("stages") or [] if s["id"] == "publish_draft"), "missing")

    if adopted:
        media = ("", "", "")
    elif selection.get("state") == "blocked":
        media = ("adopt-episode-media", "素材を採用し直す", "採用した素材が見つからないか、中身が変わっています。")
    elif "source_video" in waiting and "source_audio" in waiting:
        media = ("adopt-episode-media", "取得した素材を採用する", "使う映像と音声を決めると、文字起こしへ進めます。")
    elif "source_video" in waiting:
        media = ("fetch-source-audio", "映像から音声を取り出す", "文字起こしに使う音声がまだありません。")
    else:
        media = ("make-episode", "元配信から一本作る", "URLと区間を入れると、取得から字幕つきの出力まで続けて進みます。")

    if not status["artifacts"]["transcript"]["exists"]:
        words = ("transcribe-audio", "音声を文字起こしする", "編集案と字幕のもとになります。")
    elif not has_pack:
        words = ("init-edit-pack", "編集データを作る", "字幕と区間の保存先を用意します。")
    else:
        words = ("generate-subtitles", "字幕の下書きを作る", "文字起こしから字幕を作ります。")

    if plan and plan["state"] == "ready":
        edit = ("review-plan", "編集案を確かめて採用する", "場面・理由・欠けている役割を見て、使うかを決めます。")
    else:
        why = plan["reason"] if plan else "いまは取得した範囲のままです。字幕から一つの出来事を選びます。"
        edit = ("propose-edit-plan", "編集案を作る", why)

    # (id, label, done, (action, title, why))
    steps = [
        ("media", "素材", adopted, media),
        ("subtitles", "字幕", has_pack and subtitles > 0, words),
        ("edit", "編集", _edited(ep_dir), edit),
        ("render", "出力", bool(output), ("render-selected-output", "いまの編集で出力する", "この版の出力がまだありません。")),
        ("viewing", "試写", any(e["current"] for e in entries),
         ("make-preview-entry", "題名と縮小画像をつけて試写する", "見る人と同じ入口から全編を確かめます。")),
        ("finish", "仕上げ", _is_production(base, output),
         ("render-production", "仕上げの字幕で書き出す", "投稿の下書きには仕上げ用の出力が必要です。書き出した後に試写を作り直します。")),
        ("draft", "下書き", draft == "ready", ("build-publish-draft", "投稿の下書きを作る", "非公開の下書きです。投稿はしません。")),
    ]
    first = next((i for i, step in enumerate(steps) if not step[2]), None)
    return {
        "steps": [{"id": s[0], "label": s[1], "state": "done" if s[2] else ("next" if i == first else "todo")}
                  for i, s in enumerate(steps)],
        "next": None if first is None else dict(zip(("action", "title", "why"), steps[first][3])),
        "edit_plan": plan,
        "entries": entries,
        "source": _source(ep_dir, base, (version.get("media") or {}).get("video") or {}),
    }
