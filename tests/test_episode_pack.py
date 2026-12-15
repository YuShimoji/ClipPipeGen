"""SH-02 episode_pack: build / validate / status readback."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from src.pipeline.decision_receipt import record_decision
from src.pipeline.episode_pack import build_episode_pack, pack_self_sha256, validate_episode_pack
from src.pipeline.episode_status import build_episode_status

REPO_ROOT = Path(__file__).resolve().parent.parent


def _episode(tmp_path: Path, name: str = "ep1") -> Path:
    ep = tmp_path / "episodes" / name
    (ep / "renders" / "r1").mkdir(parents=True)
    (ep / "exports" / "e1").mkdir(parents=True)
    (ep / "materials" / "src").mkdir(parents=True)
    (ep / "materials" / "src" / "source_video.mp4").write_bytes(b"source")
    for filename in ("rights_manifest.json", "edit_pack.json", "thumbnail_patch_result.json"):
        (ep / filename).write_text("{}", encoding="utf-8")
    (ep / "material_ledger.json").write_text(
        json.dumps(
            {
                "materials": [
                    {
                        "id": "src",
                        "kind": "source_video",
                        "file_path": f"episodes/{name}/materials/src/source_video.mp4",
                        "hash_sha256": "x" * 64,
                        "byte_size": 6,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (ep / "renders" / "r1" / "rendered_video.mp4").write_bytes(b"render-1")
    (ep / "exports" / "e1" / "nle_cut_list.csv").write_text("a\n", encoding="utf-8")
    return ep


def test_build_links_artifacts_sources_and_decisions_then_validates_current(tmp_path: Path):
    ep = _episode(tmp_path)
    record_decision(
        kind="production_render",
        decision={"verdict": "accept", "reviewer": "user:t", "reviewed_at": "2026-12-09T00:00:00+00:00"},
        subjects=[("rendered_video", "episodes/ep1/renders/r1/rendered_video.mp4")],
        output_path=ep / "review" / "decisions" / "render.json",
        base_dir=tmp_path,
    )

    result = build_episode_pack(episode_dir="episodes/ep1", base_dir=tmp_path)
    pack = json.loads((ep / "episode_pack.json").read_text(encoding="utf-8"))

    assert result["written"] is True
    assert pack["pack_self_sha256"] == pack_self_sha256(pack)
    # No adoption recorded: the newest MP4 is not linked as the render (未照合).
    assert pack["artifacts"]["render"]["exists"] is False
    assert pack["artifacts"]["render"]["unmatched_count"] == 1
    assert pack["artifacts"]["publish_draft"]["exists"] is False
    assert pack["source_media"][0]["sha256_from"] == "material_ledger"
    assert pack["decisions"][0]["kind"] == "production_render"
    assert pack["decisions"][0]["state"] == "current"
    assert pack["completeness"]["north_star_linked"] is False
    assert "publish_draft" in pack["completeness"]["missing"]
    assert pack["boundary"]["production_candidate"] is False

    assert validate_episode_pack(pack_path=ep / "episode_pack.json", base_dir=tmp_path)["state"] == "current"
    status = build_episode_status(episode_dir=ep, base_dir=tmp_path)
    assert status["episode_pack"]["state"] == "current"
    assert status["decisions"][0]["verdict"] == "accept"


def test_pack_goes_stale_when_linked_files_change_or_appear(tmp_path: Path):
    ep = _episode(tmp_path)
    record_decision(
        kind="production_render",
        decision={"verdict": "accept", "reviewer": "user:t", "reviewed_at": "2026-12-09T00:00:00+00:00"},
        subjects=[("rendered_video", "episodes/ep1/renders/r1/rendered_video.mp4")],
        output_path=ep / "review" / "decisions" / "render.json",
        base_dir=tmp_path,
    )
    build_episode_pack(episode_dir=ep, base_dir=tmp_path)

    (ep / "renders" / "r1" / "rendered_video.mp4").write_bytes(b"render-2")
    (ep / "publish_draft.json").write_text("{}", encoding="utf-8")
    result = validate_episode_pack(pack_path=ep / "episode_pack.json", base_dir=tmp_path)

    assert result["state"] == "stale"
    changes = {c["slot"]: c["change"] for c in result["changes"]}
    assert "render" not in changes  # never linked without an adoption
    assert changes["publish_draft"] == "appeared"
    assert changes["decision:episodes/ep1/review/decisions/render.json"] == "state current -> stale"


def test_north_star_linked_when_all_five_slots_exist(tmp_path: Path):
    ep = _episode(tmp_path)
    (ep / "publish_draft.json").write_text("{}", encoding="utf-8")

    pack = build_episode_pack(episode_dir=ep, base_dir=tmp_path)["pack"]

    assert pack["completeness"]["north_star_linked"] is True


def test_edited_pack_is_invalid(tmp_path: Path):
    ep = _episode(tmp_path)
    build_episode_pack(episode_dir=ep, base_dir=tmp_path)
    pack = json.loads((ep / "episode_pack.json").read_text(encoding="utf-8"))
    pack["completeness"]["north_star_linked"] = True
    (ep / "episode_pack.json").write_text(json.dumps(pack), encoding="utf-8")

    assert validate_episode_pack(pack_path=ep / "episode_pack.json", base_dir=tmp_path)["state"] == "invalid"
    assert build_episode_status(episode_dir=ep, base_dir=tmp_path)["episode_pack"]["state"] == "invalid"


def test_status_reports_missing_pack(tmp_path: Path):
    ep = _episode(tmp_path)
    status = build_episode_status(episode_dir=ep, base_dir=tmp_path)
    assert status["episode_pack"]["state"] == "missing"
    assert status["decisions"] == []


def test_cli_build_then_validate_exit_codes(tmp_path: Path):
    ep = _episode(tmp_path)
    boot = "import sys; sys.path.insert(0, sys.argv.pop(1)); from src.cli.main import main; raise SystemExit(main())"

    def cli(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-c", boot, str(REPO_ROOT), *args],
            cwd=tmp_path, capture_output=True, text=True, encoding="utf-8",
        )

    built = cli("build-episode-pack", "--episode-dir", "episodes/ep1")
    assert built.returncode == 0, built.stderr
    assert "linked: 5/12 slots" in built.stdout
    assert cli("validate-episode-pack", "--episode-dir", "episodes/ep1").returncode == 0
    (ep / "edit_pack.json").write_text('{"changed": true}', encoding="utf-8")
    assert cli("validate-episode-pack", "--episode-dir", "episodes/ep1").returncode == 1
    assert cli("validate-episode-pack", "--pack", "nope.json").returncode == 2
