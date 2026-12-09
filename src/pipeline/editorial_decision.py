"""ED-19: bind a human editorial verdict to one exact rendered candidate.

The shared SH-11 recorder (``decision_receipt``) owns receipts. This module
only derives, from a candidate's ``run_manifest.json``, which files the
verdict must bind to and which SHA-256 the video must still have:

- ``artifact``: the video the person watched (``final_video.path``)
- ``manifest``: the run manifest that records source, cuts and render settings
- ``edit_pack`` / ``timeline``: the editing decision, when the output has one

``expected_sha256["artifact"]`` is the manifest's ``final_video.sha256`` so a
video that no longer matches its manifest cannot be recorded as reviewed.
Nothing here writes a verdict; the person (or the GUI form on their behalf)
does that with ``record-decision``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

EDITORIAL_KIND = "editorial"
EDITORIAL_DIMENSIONS = (
    "cut_selection",
    "context_continuity",
    "pacing",
    "captions",
    "audio_video",
)
OPTIONAL_SUBJECT_FILES = (("edit_pack", "edit_pack.json"), ("timeline", "timeline_ir.json"))


class EditorialDecisionError(ValueError):
    """Raised when a candidate output cannot name its exact subjects."""


def editorial_subjects(output_dir: str | Path) -> dict[str, Any]:
    """Subjects and expected video SHA for one rendered candidate directory."""
    folder = Path(output_dir)
    manifest_path = folder / "run_manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise EditorialDecisionError(f"run_manifest.json not found in {folder}") from None
    except ValueError as exc:
        raise EditorialDecisionError(f"run_manifest.json is not JSON: {exc}") from None
    video = manifest.get("final_video") if isinstance(manifest, dict) else None
    if not isinstance(video, dict) or not video.get("path") or not video.get("sha256"):
        raise EditorialDecisionError("run_manifest.json has no final_video.path / sha256")

    subjects: list[tuple[str, Path]] = [
        ("artifact", folder / str(video["path"])),
        ("manifest", manifest_path),
    ]
    subjects.extend(
        (role, folder / name) for role, name in OPTIONAL_SUBJECT_FILES if (folder / name).is_file()
    )
    artifact_id = str(manifest.get("artifact_id") or folder.name)
    return {
        "artifact_id": artifact_id,
        "subjects": subjects,
        "expected_sha256": {"artifact": str(video["sha256"]).lower()},
        "receipt_path": folder.parent / "decisions" / f"editorial_{artifact_id}.json",
    }


def decision_template() -> dict[str, Any]:
    """Decision JSON for the reviewer to fill; placeholders never pass validation."""
    return {
        "verdict": "<accept|bounded_repair|reject>",
        "reviewer": "<reviewer>",
        "reviewed_at": "<ISO 8601 with timezone>",
        "notes": "",
        "dimensions": {name: "<pass|needs_repair|fail>" for name in EDITORIAL_DIMENSIONS},
    }


def record_decision_command(output_dir: str | Path, decision_path: str = "<decision.json>") -> str:
    """The ``record-decision`` command that binds a verdict to this candidate."""
    info = editorial_subjects(output_dir)
    parts = [
        "uv run python -m src.cli.main record-decision",
        f"--kind {EDITORIAL_KIND}",
        f"--decision {_arg(decision_path)}",
    ]
    parts += [f"--subject {_arg(f'{role}={_posix(path)}')}" for role, path in info["subjects"]]
    parts += [f"--expect-sha256 artifact={info['expected_sha256']['artifact']}"]
    parts += [f"--output {_arg(_posix(info['receipt_path']))}"]
    return " ".join(parts)


def _posix(path: Path) -> str:
    return str(path).replace("\\", "/")


def _arg(value: str) -> str:
    return f'"{value}"' if any(ch.isspace() for ch in value) else value
