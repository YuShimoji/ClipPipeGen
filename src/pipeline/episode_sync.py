"""Share episodes between machines through one shared folder (e.g. Google Drive).

Any machine (Planner007, J, U9 …) can carry on an episode when its files are
in a shared root that every machine sees, typically a Google Drive for
desktop folder such as ``G:/マイドライブ/video-generation/ClipPipeGen/shared``:

    <root>/episodes/<episode_id>/manifest.json     every file: path, SHA-256, size
    <root>/episodes/<episode_id>/files/<path>      small files (JSON, SRT …) as they are
    <root>/objects/<sha[:2]>/<sha256>              large files (video, audio, renders) by content

``push`` uploads the local episode, ``pull`` restores it to the same relative
layout, so every command that reads ``episodes/<id>/…`` works unchanged on
the other machine. Large media are stored once per content, so the same
source in two episodes or two pushes costs nothing extra.

Two machines must not silently overwrite each other:

- ``push`` refuses when the shared manifest changed since this machine last
  pushed or pulled (someone else pushed): pull first.
- ``pull`` refuses when a local file changed since the last sync *and*
  differs from the shared copy: push it, move it aside, or pass ``force``.

Every copied file is re-hashed after copying. Nothing here deletes files on
either side, and rights / sidecar values are never read as gates.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "clippipegen.episode_sync.v1"
STATE_FILE = ".clippipegen_sync.json"
INLINE_MAX_BYTES = 2 * 1024 * 1024
OBJECT_SUFFIXES = {".mp4", ".mkv", ".webm", ".mov", ".m4a", ".wav", ".mp3", ".aac", ".opus", ".flac", ".zip", ".png", ".jpg", ".jpeg"}
SKIP_DIRS = {"__pycache__", "replays", ".pytest_cache"}
ENV_ROOT = "CLIPPIPEGEN_SHARED_ROOT"


class SyncError(ValueError):
    def __init__(self, code: str, message: str, **detail: Any) -> None:
        super().__init__(message)
        self.code = code
        self.detail = detail


def shared_root(value: str | Path | None) -> Path:
    raw = value or os.environ.get(ENV_ROOT)
    if not raw:
        raise SyncError("no_shared_root", f"pass --shared-root or set {ENV_ROOT} to the shared (Drive) folder")
    root = Path(raw)
    if not root.is_dir():
        raise SyncError("shared_root_missing", f"shared folder not found on this machine: {root}")
    return root


def scan(ep_dir: Path) -> dict[str, dict[str, Any]]:
    """Every file of the episode with its SHA-256 and how it is stored remotely."""
    files: dict[str, dict[str, Any]] = {}
    for path in sorted(ep_dir.rglob("*")):
        if not path.is_file() or path.name == STATE_FILE or path.suffix == ".tmp":
            continue
        rel = path.relative_to(ep_dir)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        size = path.stat().st_size
        store = "object" if size > INLINE_MAX_BYTES or path.suffix.lower() in OBJECT_SUFFIXES else "inline"
        files[rel.as_posix()] = {"sha256": _sha256(path), "byte_size": size, "store": store}
    return files


def push(*, episode_dir: str | Path, root: Path, machine: str | None = None, force: bool = False) -> dict[str, Any]:
    ep_dir = Path(episode_dir)
    if not ep_dir.is_dir():
        raise SyncError("episode_missing", f"episode folder not found: {ep_dir}")
    episode_id = ep_dir.name
    remote = root / "episodes" / episode_id
    remote_manifest = _read_manifest(remote)
    state = _read_state(ep_dir)
    if remote_manifest and not force and remote_manifest["manifest_sha256"] != state.get("manifest_sha256"):
        raise SyncError(
            "remote_changed",
            f"{episode_id} on the shared folder was pushed from {remote_manifest.get('pushed_from')} at "
            f"{remote_manifest.get('pushed_at')} after this machine last synced; pull first",
        )
    files = scan(ep_dir)
    uploaded, reused = [], 0
    for rel, info in files.items():
        if info["store"] == "object":
            target = _object_path(root, info["sha256"])
            if target.is_file() and target.stat().st_size == info["byte_size"]:
                reused += 1
                continue
            _copy_verified(ep_dir / rel, target, info["sha256"])
        else:
            previous = ((remote_manifest or {}).get("files") or {}).get(rel) or {}
            if previous.get("sha256") == info["sha256"] and (remote / "files" / rel).is_file():
                reused += 1
                continue
            _copy_verified(ep_dir / rel, remote / "files" / rel, info["sha256"])
        uploaded.append(rel)
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "episode_id": episode_id,
        "pushed_from": machine or platform.node(),
        "pushed_at": _now(),
        "parent_manifest_sha256": remote_manifest["manifest_sha256"] if remote_manifest else None,
        "files": files,
    }
    manifest["manifest_sha256"] = _manifest_sha(manifest)
    _write_json(remote / "manifest.json", manifest)
    _write_state(ep_dir, manifest)
    return {
        "state": "pushed",
        "episode_id": episode_id,
        "manifest_sha256": manifest["manifest_sha256"],
        "uploaded": uploaded,
        "unchanged": reused,
        "file_count": len(files),
        "outside_episode": _ledger_outside(ep_dir),
    }


def pull(*, episode_id: str, episodes_dir: str | Path, root: Path, force: bool = False) -> dict[str, Any]:
    remote = root / "episodes" / episode_id
    manifest = _read_manifest(remote)
    if manifest is None:
        raise SyncError("not_shared", f"no shared copy of {episode_id} under {root}")
    ep_dir = Path(episodes_dir) / episode_id
    state = _read_state(ep_dir) if ep_dir.is_dir() else {}
    synced = state.get("files") or {}
    local = scan(ep_dir) if ep_dir.is_dir() else {}
    conflicts = [
        rel
        for rel, info in local.items()
        if rel in manifest["files"]
        and info["sha256"] != manifest["files"][rel]["sha256"]
        and info["sha256"] != (synced.get(rel) or {}).get("sha256")
    ]
    if conflicts and not force:
        raise SyncError("local_changed", f"{len(conflicts)} local file(s) changed since the last sync and differ from the shared copy", files=conflicts)
    written, missing_objects = [], []
    for rel, info in manifest["files"].items():
        if (local.get(rel) or {}).get("sha256") == info["sha256"]:
            continue
        source = _object_path(root, info["sha256"]) if info["store"] == "object" else remote / "files" / rel
        if not source.is_file():
            missing_objects.append(rel)  # Drive may still be syncing it down
            continue
        _copy_verified(source, ep_dir / rel, info["sha256"])
        written.append(rel)
    if missing_objects:
        return {"state": "incomplete", "episode_id": episode_id, "written": written, "not_yet_on_this_machine": missing_objects}
    _write_state(ep_dir, manifest)
    local_only = sorted(set(scan(ep_dir)) - set(manifest["files"]))
    return {"state": "pulled", "episode_id": episode_id, "manifest_sha256": manifest["manifest_sha256"], "pushed_from": manifest.get("pushed_from"), "written": written, "local_only": local_only}


def status(*, episode_dir: str | Path, root: Path) -> dict[str, Any]:
    ep_dir = Path(episode_dir)
    remote_manifest = _read_manifest(root / "episodes" / ep_dir.name)
    state = _read_state(ep_dir) if ep_dir.is_dir() else {}
    local = scan(ep_dir) if ep_dir.is_dir() else {}
    synced = state.get("files") or {}
    changed_here = sorted(rel for rel, info in local.items() if info["sha256"] != (synced.get(rel) or {}).get("sha256"))
    remote_moved = bool(remote_manifest and remote_manifest["manifest_sha256"] != state.get("manifest_sha256"))
    if not remote_manifest:
        verdict = "not_shared"
    elif remote_moved and changed_here:
        verdict = "both_changed"
    elif remote_moved:
        verdict = "pull_needed"
    elif changed_here:
        verdict = "push_needed"
    else:
        verdict = "in_sync"
    return {
        "episode_id": ep_dir.name,
        "verdict": verdict,
        "changed_here": changed_here,
        "shared": remote_manifest and {k: remote_manifest.get(k) for k in ("pushed_from", "pushed_at", "manifest_sha256")},
    }


def list_shared(root: Path) -> list[dict[str, Any]]:
    out = []
    for manifest_path in sorted((root / "episodes").glob("*/manifest.json")):
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        size = sum(f["byte_size"] for f in m["files"].values())
        out.append({"episode_id": m["episode_id"], "pushed_from": m.get("pushed_from"), "pushed_at": m.get("pushed_at"), "file_count": len(m["files"]), "total_bytes": size})
    return out


# ---------- internals ----------


def _ledger_outside(ep_dir: Path) -> list[dict[str, str]]:
    """Ledger materials stored outside the episode folder: they are not shared by push."""
    path = ep_dir / "material_ledger.json"
    if not path.is_file():
        return []
    out = []
    for m in json.loads(path.read_text(encoding="utf-8")).get("materials") or []:
        fp = str(m.get("file_path") or "").replace("\\", "/")
        if fp and f"/{ep_dir.name}/" not in f"/{fp}" :
            out.append({"material_id": str(m.get("id")), "file_path": fp})
    return out



def _object_path(root: Path, sha: str) -> Path:
    return root / "objects" / sha[:2] / sha


def _copy_verified(source: Path, target: Path, sha: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=target.parent, suffix=".tmp")
    os.close(fd)
    try:
        shutil.copyfile(source, tmp)
        if _sha256(Path(tmp)) != sha:
            raise SyncError("copy_mismatch", f"copy of {source.name} does not match its SHA-256 (source changed or disk error)")
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _read_manifest(remote: Path) -> dict[str, Any] | None:
    path = remote / "manifest.json"
    if not path.is_file():
        return None
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != SCHEMA_VERSION or manifest.get("manifest_sha256") != _manifest_sha(manifest):
        raise SyncError("manifest_broken", f"{path} is not a valid {SCHEMA_VERSION} manifest")
    return manifest


def _manifest_sha(manifest: dict[str, Any]) -> str:
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def _read_state(ep_dir: Path) -> dict[str, Any]:
    path = ep_dir / STATE_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _write_state(ep_dir: Path, manifest: dict[str, Any]) -> None:
    ep_dir.mkdir(parents=True, exist_ok=True)
    _write_json(ep_dir / STATE_FILE, {"manifest_sha256": manifest["manifest_sha256"], "synced_at": _now(), "files": manifest["files"]})


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, path)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()
