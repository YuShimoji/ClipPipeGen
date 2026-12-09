import os
from pathlib import Path

from src.pipeline.episode_status import build_episode_status
from src.pipeline.review_surface import (
    LEGACY_SURFACE_NAME,
    discover_review_surfaces,
    resolve_review_surface,
)


def _surface(ep_dir: Path, name: str, files: tuple[str, ...], mtime: float | None = None) -> Path:
    path = ep_dir / "review" / name
    path.mkdir(parents=True, exist_ok=True)
    for filename in files:
        target = path / filename
        target.write_text("<html></html>" if filename.endswith(".html") else "{}", encoding="utf-8")
        if mtime is not None:
            os.utime(target, (mtime, mtime))
    return path


def test_no_review_dir_falls_back_to_legacy_name(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep"
    ep_dir.mkdir(parents=True)
    assert discover_review_surfaces(ep_dir) == []
    path, source = resolve_review_surface(ep_dir)
    assert path == ep_dir / "review" / LEGACY_SURFACE_NAME
    assert source == "default"


def test_discovery_skips_decisions_and_dirs_without_markers(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep"
    _surface(ep_dir, "decisions", ("cut_review_report.html",))
    _surface(ep_dir, "scratch", ("notes.txt",))
    found = _surface(ep_dir, "ep_cut_review", ("cut_review_report.html", "evidence_summary.html"))
    surfaces = discover_review_surfaces(ep_dir)
    assert [item["name"] for item in surfaces] == ["ep_cut_review"]
    assert surfaces[0]["markers"] == ["cut_review_report.html", "evidence_summary.html"]
    assert resolve_review_surface(ep_dir) == (found, "discovered")


def test_legacy_surface_wins_then_newest(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep"
    _surface(ep_dir, "older_review", ("cut_review_report.html",), mtime=1_000)
    _surface(ep_dir, "newer_review", ("cut_decision_packet.json",), mtime=2_000)
    assert [item["name"] for item in discover_review_surfaces(ep_dir)] == ["newer_review", "older_review"]
    _surface(ep_dir, LEGACY_SURFACE_NAME, ("evidence_summary.html",), mtime=500)
    assert discover_review_surfaces(ep_dir)[0]["name"] == LEGACY_SURFACE_NAME


def test_operator_review_reads_a_non_legacy_surface(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep2"
    _surface(
        ep_dir,
        "ep2_cut_review",
        ("cut_review_report.html", "evidence_summary.html", "non_repo_artifact_handoff.html"),
    )
    status = build_episode_status(episode_dir=ep_dir, base_dir=tmp_path)
    operator = status["operator_review"]
    assert operator["review_surface"] == "ep2_cut_review"
    assert operator["surface_source"] == "discovered"
    assert operator["review_surface_path"] == "episodes/ep2/review/ep2_cut_review"
    assert operator["review_ready"] is True
    assert "ep2_cut_review review" in operator["next_human_action"]
    assert [item["name"] for item in operator["surfaces"]] == ["ep2_cut_review"]


def test_legacy_episode_keeps_r3_wording(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "jp"
    _surface(
        ep_dir,
        LEGACY_SURFACE_NAME,
        ("cut_review_report.html", "evidence_summary.html", "non_repo_artifact_handoff.html"),
    )
    operator = build_episode_status(episode_dir=ep_dir, base_dir=tmp_path)["operator_review"]
    assert operator["review_surface"] == LEGACY_SURFACE_NAME
    assert "Parse current R3 JSON/HTML readbacks first" in operator["next_human_action"]


def test_final_cut_decision_reads_discovered_surface(tmp_path: Path):
    ep_dir = tmp_path / "episodes" / "ep3"
    surface = _surface(ep_dir, "ep3_review", ())
    (surface / "cut_decision_packet.json").write_text(
        '{"summary": {"keep_cut_ids": ["cut_001"]}, "next_step": {"recommended": "x"}}',
        encoding="utf-8",
    )
    final_cut = build_episode_status(episode_dir=ep_dir, base_dir=tmp_path)["final_cut_decision"]
    assert final_cut["state"] == "ready"
    assert final_cut["keep_cut_ids"] == ["cut_001"]


def test_review_bundle_defaults_to_discovered_surface(tmp_path: Path):
    from src.pipeline.episode_review_bundle import build_episode_review_bundle

    ep_dir = tmp_path / "episodes" / "ep4"
    surface = _surface(ep_dir, "ep4_cut_review", ("cut_review_report.html", "evidence_summary.html"))
    result = build_episode_review_bundle(episode_dir=ep_dir, base_dir=tmp_path)
    assert Path(result["manifest_path"]).parent == surface / "human_preview_session"
