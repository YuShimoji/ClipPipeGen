"""Stage one, unit 4: an entry (title + real-frame thumbnail) for a full render, and viewing notes.

An *entry* is what a viewer sees before pressing play: a title and a
thumbnail cut from a real frame of the render. It is versioned on its own
(``review/entries.json``), bound to the exact output bytes it introduces, so
changing only the title or the frame makes a new entry over the same, unchanged
render (the render's SHA-256 does not move).

Each entry gets a small viewing page (``review/entries/<entry_id>/index.html``)
that plays the render under that title and thumbnail and lets the viewer mark
moments with a note. The page downloads the notes as JSON; ``import_notes``
maps every marked output time back through the render's recipe to the use id
and the source time, so a finding leads straight to the place to change.

Nothing here approves the render, the title or the thumbnail.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import use_timeline
from .episode_selection import build_selection_status

SCHEMA_VERSION = "clippipegen.preview_entries.v1"
ENTRIES = Path("review") / "entries.json"
FINDINGS = Path("review") / "findings.json"


class EntryError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


CutStill = Callable[[Path, float, Path], bool]
Probe = Callable[[Path], "float | None"]


def make_entry(*, episode_dir: str | Path, base_dir: str | Path, title: str, made_by: str, cut_still: CutStill, probe_duration: Probe,
               frame_time: float | None = None) -> dict[str, Any]:
    """``cut_still`` / ``probe_duration`` come from src.integrations.render.still_frame (kept out of the pipeline)."""
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    if not title.strip() or not made_by.strip():
        raise EntryError("invalid_input", "title and made_by are required")
    current = build_selection_status(ep_dir, base).get("current_output")
    if not current:
        raise EntryError("no_current_output", "render the episode first; an entry introduces the current output")
    video = base / current["path"]
    recipe = _recipe(video)
    duration = (recipe or {}).get("_duration") or probe_duration(video)
    if frame_time is None:
        frame_time = round(duration / 3, 3) if duration else 1.0
    if duration and not (0 <= frame_time < duration):
        raise EntryError("bad_frame_time", f"frame time must be within 0..{duration}")
    doc = _load(ep_dir, ENTRIES, {"schema_version": SCHEMA_VERSION, "entries": []})
    entry_id = f"entry_{len(doc['entries']) + 1:03d}"
    folder = ep_dir / "review" / "entries" / entry_id
    folder.mkdir(parents=True, exist_ok=True)
    thumb = folder / "thumbnail.jpg"
    if not cut_still(video, frame_time, thumb):
        raise EntryError("frame_failed", f"could not cut a frame at {frame_time}s from {video.name}")
    entry = {
        "entry_id": entry_id,
        "title": title.strip(),
        "output_id": current["output_id"],
        "output_path": current["path"],
        "output_sha256": current["sha256"],
        "thumbnail": {"path": _display(thumb, base), "sha256": _sha256(thumb), "frame_output_time": frame_time,
                      "frame_source": _to_source(recipe, frame_time)},
        "made_by": made_by.strip(),
        "made_at": _now(),
    }
    page = folder / "index.html"
    page.write_text(_page(entry, os.path.relpath(video, folder).replace(os.sep, "/")), encoding="utf-8")
    entry["page"] = _display(page, base)
    doc["entries"].append(entry)
    _write(ep_dir, ENTRIES, doc)
    return entry


def import_notes(*, episode_dir: str | Path, base_dir: str | Path, notes_path: str | Path, viewer: str, setting: str = "") -> dict[str, Any]:
    """Attach a viewing's notes to the entry and map each moment to use id and source time."""
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    notes = json.loads(Path(notes_path).read_text(encoding="utf-8"))
    entries = {e["entry_id"]: e for e in _load(ep_dir, ENTRIES, {"entries": []})["entries"]}
    entry = entries.get(notes.get("entry_id"))
    if entry is None:
        raise EntryError("unknown_entry", f"notes are for an unknown entry: {notes.get('entry_id')}")
    video = base / entry["output_path"]
    if not video.is_file() or _sha256(video) != entry["output_sha256"]:
        raise EntryError("output_changed", "the render this entry introduces is gone or changed; notes cannot be placed")
    recipe = _recipe(video)
    mapped = []
    for note in notes.get("notes") or []:
        t = float(note["output_time"])
        mapped.append({"output_time": round(t, 3), "text": str(note.get("text") or ""), "source": _to_source(recipe, t)})
    doc = _load(ep_dir, FINDINGS, {"schema_version": "clippipegen.viewing_findings.v1", "viewings": []})
    viewing = {
        "viewing_id": f"view_{len(doc['viewings']) + 1:03d}",
        "entry_id": entry["entry_id"],
        "output_sha256": entry["output_sha256"],
        "viewer": viewer,
        "setting": setting,
        "first_impression": str(notes.get("first_impression") or ""),
        "notes": mapped,
        "imported_at": _now(),
    }
    doc["viewings"].append(viewing)
    _write(ep_dir, FINDINGS, doc)
    return viewing


def export_entry(*, episode_dir: str | Path, base_dir: str | Path, entry_id: str, dest_dir: str | Path) -> dict[str, Any]:
    """Copy one entry's page, thumbnail and render to a folder (e.g. the shared Drive folder) that opens on its own."""
    base = Path(base_dir).resolve()
    ep_dir = _resolve(episode_dir, base)
    entry = next((e for e in _load(ep_dir, ENTRIES, {"entries": []})["entries"] if e["entry_id"] == entry_id), None)
    if entry is None:
        raise EntryError("unknown_entry", f"no entry {entry_id}")
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(base / entry["thumbnail"]["path"], dest / "thumbnail.jpg")
    video = dest / "video.mp4"
    shutil.copyfile(base / entry["output_path"], video)
    if _sha256(video) != entry["output_sha256"]:
        raise EntryError("copy_mismatch", "the copied render does not match the entry's SHA-256")
    (dest / "index.html").write_text(_page(entry, "video.mp4"), encoding="utf-8")
    return {"entry_id": entry_id, "dest": str(dest), "video": str(video), "video_sha256": entry["output_sha256"]}


def export_multicam_entry(
    *,
    artifact_dir: str | Path,
    dest_dir: str | Path,
    cut_still: CutStill,
    probe_duration: Probe,
    title: str | None = None,
    frame_time: float | None = None,
) -> dict[str, Any]:
    """Export an ED-14 multicam artifact as a standalone viewing page, thumbnail and video."""
    folder = Path(artifact_dir).resolve()
    manifest_path = folder / "run_manifest.json"
    if not manifest_path.is_file():
        raise EntryError("missing_manifest", f"run_manifest.json not found in {folder}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise EntryError("invalid_manifest", f"run_manifest.json is not valid JSON: {exc}") from None
    if not isinstance(manifest, dict) or manifest.get("schema_version") != "clippipegen.ed14.multicam_manifest.v1":
        raise EntryError("invalid_manifest", "expected clippipegen.ed14.multicam_manifest.v1")
    artifact_id = str(manifest.get("artifact_id") or "").strip()
    final_video = manifest.get("final_video") if isinstance(manifest.get("final_video"), dict) else {}
    video_rel = str(final_video.get("path") or "")
    expected_sha = str(final_video.get("sha256") or "")
    if not artifact_id or not video_rel or not expected_sha:
        raise EntryError("invalid_manifest", "manifest must name artifact_id, final_video.path and final_video.sha256")
    source_video = folder / video_rel
    if not source_video.is_file():
        raise EntryError("missing_video", f"final video not found at {source_video}")
    if _sha256(source_video) != expected_sha:
        raise EntryError("output_changed", "final video SHA-256 does not match run_manifest.json")

    resolved_title = (title if title is not None else str(manifest.get("title") or artifact_id)).strip()
    if not resolved_title:
        raise EntryError("invalid_input", "title must not be empty")
    duration = (manifest.get("media_readback") or {}).get("duration_seconds")
    if duration is None:
        duration = probe_duration(source_video)
    if frame_time is None:
        frame_time = round(float(duration) / 3, 3) if duration else 1.0
    if duration is not None and not (0 <= frame_time < float(duration)):
        raise EntryError("bad_frame_time", f"frame time must be within 0..{duration}")

    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    thumb = dest / "thumbnail.jpg"
    if not cut_still(source_video, frame_time, thumb):
        raise EntryError("frame_failed", f"could not cut a frame at {frame_time}s from {source_video.name}")
    dest_video = dest / "video.mp4"
    shutil.copyfile(source_video, dest_video)
    if _sha256(dest_video) != expected_sha:
        raise EntryError("copy_mismatch", "the copied render does not match the manifest SHA-256")

    copied_judgment: str | None = None
    judgment_src = folder / "judgment.json"
    if judgment_src.is_file():
        judgment_dst = dest / "judgment.json"
        shutil.copyfile(judgment_src, judgment_dst)
        copied_judgment = str(judgment_dst)

    entry_meta = {"entry_id": artifact_id, "title": resolved_title, "output_sha256": expected_sha}
    page = dest / "index.html"
    page.write_text(_page(entry_meta, "video.mp4"), encoding="utf-8")
    return {
        "artifact_id": artifact_id,
        "title": resolved_title,
        "dest": str(dest),
        "page": str(page),
        "thumbnail": str(thumb),
        "frame_output_time": frame_time,
        "video": str(dest_video),
        "video_sha256": expected_sha,
        "judgment": copied_judgment,
    }


# ---------- internals ----------


def _recipe(video: Path) -> dict[str, Any] | None:
    path = video.parent / "recipe.json"
    if not path.is_file():
        return None
    recipe = json.loads(path.read_text(encoding="utf-8"))
    recipe["_timeline"] = use_timeline.build_timeline(recipe["uses"])
    recipe["_duration"] = recipe["_timeline"]["output_duration"]
    return recipe


def _to_source(recipe: dict[str, Any] | None, t: float) -> dict[str, Any] | None:
    if not recipe:
        return None
    return use_timeline.output_to_source(recipe["_timeline"], t)


def _page(entry: dict[str, Any], video_rel: str) -> str:
    title = html.escape(entry["title"])
    data = html.escape(json.dumps({"entry_id": entry["entry_id"], "output_sha256": entry["output_sha256"]}))
    return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>
body{{font-family:system-ui,sans-serif;margin:0;padding:12px;max-width:960px}}
.card img{{width:100%;border-radius:8px;display:block}} .card h1{{font-size:18px;margin:8px 0}}
video{{width:100%;display:none;background:#000}} textarea,input{{width:100%;box-sizing:border-box;font-size:15px}}
button{{font-size:15px;padding:8px 12px;margin:6px 6px 0 0}} li{{margin:4px 0}}
</style></head><body data-entry="{data}">
<div class="card" id="card"><img src="thumbnail.jpg" alt=""><h1>{title}</h1><button id="play">再生する</button></div>
<video id="v" src="{html.escape(video_rel)}" controls playsinline></video>
<p><input id="note" placeholder="気づいたこと（迷った・笑った・宛先が分からない など）"><button id="mark">いまの位置に記録</button></p>
<ol id="list"></ol>
<p><textarea id="first" rows="3" placeholder="見終わった直後の第一声"></textarea></p>
<button id="save">所見を保存（JSON）</button>
<script>
const meta = JSON.parse(document.body.dataset.entry); const v = document.getElementById('v'); const notes = [];
document.getElementById('play').onclick = () => {{ document.getElementById('card').style.display='none'; v.style.display='block'; v.play(); }};
document.getElementById('mark').onclick = () => {{
  const text = document.getElementById('note').value; notes.push({{output_time: v.currentTime, text}});
  const li = document.createElement('li'); li.textContent = v.currentTime.toFixed(1) + '秒: ' + text; document.getElementById('list').append(li);
  document.getElementById('note').value = '';
}};
document.getElementById('save').onclick = () => {{
  const body = JSON.stringify({{...meta, first_impression: document.getElementById('first').value, notes}}, null, 2);
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([body], {{type: 'application/json'}}));
  a.download = meta.entry_id + '_notes.json'; a.click();
}};
</script></body></html>
"""


def _load(ep_dir: Path, rel: Path, default: dict[str, Any]) -> dict[str, Any]:
    path = ep_dir / rel
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default


def _write(ep_dir: Path, rel: Path, doc: dict[str, Any]) -> None:
    path = ep_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, path)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve(value: str | Path, base: Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base / path


def _display(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base).as_posix()
    except ValueError:
        return path.as_posix()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
