"""Sharing episodes between machines through one shared (Drive) folder."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.pipeline import episode_sync as es


def _episode(root: Path, name: str = "ep1") -> Path:
    ep = root / "episodes" / name
    (ep / "materials" / "vid").mkdir(parents=True)
    (ep / "materials" / "vid" / "source_video.mp4").write_bytes(b"V" * 1000)
    (ep / "edit_pack.json").write_text('{"subtitles": []}', encoding="utf-8")
    (ep / "material_ledger.json").write_text(json.dumps({"materials": [
        {"id": "vid", "file_path": f"episodes/{name}/materials/vid/source_video.mp4"},
        {"id": "far", "file_path": "D:/elsewhere/a.wav"},
    ]}), encoding="utf-8")
    return ep


@pytest.fixture()
def machines(tmp_path: Path):
    shared = tmp_path / "drive"
    shared.mkdir()
    return tmp_path / "planner007", tmp_path / "j", shared


def test_push_then_pull_restores_the_same_files_and_media_once(machines) -> None:
    a, b, shared = machines
    ep = _episode(a)
    first = es.push(episode_dir=ep, root=shared, machine="planner007")
    assert first["file_count"] == 3 and first["outside_episode"] == [{"material_id": "far", "file_path": "D:/elsewhere/a.wav"}]
    assert len(list((shared / "objects").rglob("*"))) == 2  # one shard dir + one object (the video)

    pulled = es.pull(episode_id="ep1", episodes_dir=b / "episodes", root=shared)
    assert pulled["state"] == "pulled" and pulled["pushed_from"] == "planner007"
    assert (b / "episodes/ep1/materials/vid/source_video.mp4").read_bytes() == b"V" * 1000
    assert es.status(episode_dir=b / "episodes/ep1", root=shared)["verdict"] == "in_sync"

    again = es.push(episode_dir=ep, root=shared, machine="planner007")
    assert again["unchanged"] == 3 and again["uploaded"] == []


def test_push_refuses_when_another_machine_pushed_since_the_last_sync(machines) -> None:
    a, b, shared = machines
    ep_a = _episode(a)
    es.push(episode_dir=ep_a, root=shared, machine="planner007")
    es.pull(episode_id="ep1", episodes_dir=b / "episodes", root=shared)
    (b / "episodes/ep1/edit_pack.json").write_text('{"subtitles": [1]}', encoding="utf-8")
    es.push(episode_dir=b / "episodes/ep1", root=shared, machine="j")

    (ep_a / "edit_pack.json").write_text('{"subtitles": [2]}', encoding="utf-8")
    assert es.status(episode_dir=ep_a, root=shared)["verdict"] == "both_changed"
    with pytest.raises(es.SyncError) as err:
        es.push(episode_dir=ep_a, root=shared, machine="planner007")
    assert err.value.code == "remote_changed"
    with pytest.raises(es.SyncError) as err:
        es.pull(episode_id="ep1", episodes_dir=a / "episodes", root=shared)
    assert err.value.code == "local_changed" and err.value.detail["files"] == ["edit_pack.json"]


def test_pull_brings_unchanged_local_files_up_to_date(machines) -> None:
    a, b, shared = machines
    ep_a = _episode(a)
    es.push(episode_dir=ep_a, root=shared, machine="planner007")
    es.pull(episode_id="ep1", episodes_dir=b / "episodes", root=shared)
    (b / "episodes/ep1/edit_pack.json").write_text('{"subtitles": [1]}', encoding="utf-8")
    es.push(episode_dir=b / "episodes/ep1", root=shared, machine="j")
    assert es.status(episode_dir=ep_a, root=shared)["verdict"] == "pull_needed"
    result = es.pull(episode_id="ep1", episodes_dir=a / "episodes", root=shared)
    assert result["written"] == ["edit_pack.json"]
    assert (ep_a / "edit_pack.json").read_text(encoding="utf-8") == '{"subtitles": [1]}'


def test_pull_waits_for_objects_drive_has_not_delivered_yet(machines) -> None:
    a, b, shared = machines
    es.push(episode_dir=_episode(a), root=shared, machine="planner007")
    for obj in (shared / "objects").rglob("*"):
        if obj.is_file():
            obj.unlink()
    result = es.pull(episode_id="ep1", episodes_dir=b / "episodes", root=shared)
    assert result["state"] == "incomplete" and result["not_yet_on_this_machine"] == ["materials/vid/source_video.mp4"]
    assert not (b / "episodes/ep1" / es.STATE_FILE).exists()


def test_missing_shared_root_is_explained(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv(es.ENV_ROOT, raising=False)
    with pytest.raises(es.SyncError) as err:
        es.shared_root(None)
    assert err.value.code == "no_shared_root"
    with pytest.raises(es.SyncError) as err:
        es.shared_root(tmp_path / "nope")
    assert err.value.code == "shared_root_missing"
