"""Discover review surfaces under an episode's review/ directory (SH-07b).

A review surface is one directory under ``<episode>/review/`` holding the
HTML/JSON reports a person reviews (cut review report, evidence summary, cut
decision packet, ...). The JP pilot keeps its surface at
``review/jp_pilot01r3_cut_review``; other episodes may name theirs freely.

Discovery is readback only: it picks which directory status-episode and
build-episode-review-bundle read by default. It does not judge the reports.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

LEGACY_SURFACE_NAME = "jp_pilot01r3_cut_review"

# Directories under review/ that are not review surfaces themselves.
NON_SURFACE_DIRS = frozenset({"decisions"})

# A directory counts as a surface when it holds at least one of these files.
SURFACE_MARKERS = (
    "review_surface.json",
    "cut_review_report.html",
    "evidence_summary.html",
    "cut_decision_packet.json",
    "cut_decision_report.html",
    "representative_visual_proof_report.json",
    "subtitle_overlay_visual_proof_report.json",
    "non_repo_artifact_handoff.html",
)


def discover_review_surfaces(episode_dir: Path) -> list[dict[str, Any]]:
    """Return the review surfaces of an episode, preferred first.

    Order: the legacy JP pilot surface when present, then by the newest marker
    file (most recent first), then by name.
    """
    review_root = Path(episode_dir) / "review"
    if not review_root.is_dir():
        return []
    surfaces: list[dict[str, Any]] = []
    for child in review_root.iterdir():
        if not child.is_dir() or child.name in NON_SURFACE_DIRS or child.name.startswith("."):
            continue
        markers = [name for name in SURFACE_MARKERS if (child / name).is_file()]
        if not markers:
            continue
        newest = max((child / name).stat().st_mtime for name in markers)
        surfaces.append(
            {
                "name": child.name,
                "path": child,
                "markers": markers,
                "mtime": newest,
                "legacy": child.name == LEGACY_SURFACE_NAME,
            }
        )
    surfaces.sort(key=lambda item: (not item["legacy"], -item["mtime"], item["name"]))
    return surfaces


def resolve_review_surface(episode_dir: Path) -> tuple[Path, str]:
    """Pick the directory to read by default and say how it was chosen.

    Returns ``(path, source)`` where source is ``discovered`` when a surface
    with marker files exists, or ``default`` when none does (the legacy name
    is used so existing missing-artifact readbacks keep their paths).
    """
    surfaces = discover_review_surfaces(episode_dir)
    if surfaces:
        return surfaces[0]["path"], "discovered"
    return Path(episode_dir) / "review" / LEGACY_SURFACE_NAME, "default"
