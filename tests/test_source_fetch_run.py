"""EWS-06: run-source-fetch connects a ready fetch-prep plan to the INT-02 fetch CLIs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from src.cli import run_source_fetch as cli
from src.pipeline import source_fetch_run as sfr
from src.pipeline.episode_workspace import EpisodeWorkspaceError, find_unexpected_media_like_files

URL = "https://www.youtube.com/watch?v=VID&si=tracking"


def _workspace(root: Path, *, decision: str = "ok", allows: bool = True, rights: bool = True) -> Path:
    ws = root / "episodes" / "ep_fetch"
    ws.mkdir(parents=True)
    (ws / "source_fetch_prep_plan.json").write_text(
        json.dumps(
            {
                "episode_id": "ep_fetch",
                "prep_state": sfr.READY_STATE if decision == "ok" and allows else "blocked",
                "blocked_reason": None,
                "source_url": URL,
            }
        ),
        encoding="utf-8",
    )
    (ws / "source_identity.decision.json").write_text(
        json.dumps({"identity_decision": decision, "allows_fetch_prep": allows, "reviewer": "user:op"}),
        encoding="utf-8",
    )
    if rights:
        (ws / "rights_manifest.json").write_text(json.dumps({"episode_id": "ep_fetch"}), encoding="utf-8")
    return ws


def _fake_cli(ws: Path, calls: list, fail: set[str] = frozenset()):
    names = {"fetch-source-video": "source_video.mp4", "fetch-source-audio": "source.wav",
             "fetch-source-subtitles": "source_subtitles.ja.json3"}

    def runner(subcommand: str, argv: list[str]) -> int:
        calls.append((subcommand, argv))
        if subcommand in fail:
            return 1
        if "--dry-run" in argv:
            return 0
        material_id = argv[argv.index("--material-id") + 1]
        mdir = ws / "materials" / material_id
        mdir.mkdir(parents=True, exist_ok=True)
        asset = mdir / names[subcommand]
        asset.write_bytes(b"x")
        rel = f"episodes/ep_fetch/materials/{material_id}/{asset.name}"
        (mdir / "fetch_receipt.json").write_text(
            json.dumps({"output_path": rel, "sha256": "h", "byte_size": 1, "warnings": ["w"]}), encoding="utf-8"
        )
        ledger_path = ws / "material_ledger.json"
        ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.exists() else {"materials": []}
        ledger["materials"].append({"id": material_id, "file_path": rel})
        ledger_path.write_text(json.dumps(ledger), encoding="utf-8")
        return 0

    return runner


@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({"decision": "hold"}, "prep plan state"),
        ({"decision": "ok", "allows": False}, "does not allow fetch"),
        ({"rights": False}, "init-episode --episode-id ep_fetch"),
    ],
)
def test_readiness_blocks_without_ok_decision_or_rights_skeleton(tmp_path, monkeypatch, kwargs, message):
    monkeypatch.chdir(tmp_path)
    ws = _workspace(tmp_path, **kwargs)
    readiness = sfr.check_readiness(ws)
    assert not readiness["ok"]
    assert any(message in issue for issue in readiness["issues"])
    with pytest.raises(EpisodeWorkspaceError):
        sfr.run_source_fetch(workspace=ws, options=sfr.FetchOptions(), cli_runner=_fake_cli(ws, []))


def test_decision_changed_after_plan_blocks_fetch(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ws = _workspace(tmp_path)
    (ws / "source_identity.decision.json").write_text(
        json.dumps({"identity_decision": "ng", "allows_fetch_prep": False}), encoding="utf-8"
    )
    assert any("source_identity_rejected" in i for i in sfr.check_readiness(ws)["issues"])


def test_run_fetches_all_kinds_writes_planned_receipt_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ws = _workspace(tmp_path)
    calls: list = []
    options = sfr.FetchOptions(extra_args=cli.tool_args(None, None, None))
    result = sfr.run_source_fetch(workspace=ws, options=options, cli_runner=_fake_cli(ws, calls))
    assert result["outcome"] == "complete"
    assert [c[0] for c in calls] == ["fetch-source-video", "fetch-source-audio", "fetch-source-subtitles"]
    video_argv = calls[0][1]
    assert video_argv[video_argv.index("--root") + 1] == "episodes"
    assert video_argv[video_argv.index("--mode") + 1] == "yt-dlp-video"
    assert calls[2][1][calls[2][1].index("--prefer") + 1] == "manual"
    receipt = json.loads((ws / "materials" / "source" / "source_fetch_receipt.json").read_text(encoding="utf-8"))
    assert receipt["source_url"].startswith("https://www.youtube.com/watch")
    assert "si=tracking" not in receipt["source_url"]
    assert receipt["decision_snapshot"]["identity_decision"] == "ok"
    assert receipt["rights_approved"] is False
    assert receipt["attempts"][0]["steps"][0]["output_path"].endswith("source_video.mp4")
    # 取得済み（台帳登録済み）の媒体は inspection の想定外 media に数えない
    assert find_unexpected_media_like_files(ws) == []

    calls.clear()
    again = sfr.run_source_fetch(workspace=ws, options=sfr.FetchOptions(), cli_runner=_fake_cli(ws, calls))
    assert calls == []
    assert {s["status"] for s in again["steps"]} == {"already_present"}
    receipt = json.loads((ws / "materials" / "source" / "source_fetch_receipt.json").read_text(encoding="utf-8"))
    assert len(receipt["attempts"]) == 2


def test_partial_failure_and_dry_run(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ws = _workspace(tmp_path)
    dry = sfr.run_source_fetch(
        workspace=ws, options=sfr.FetchOptions(), cli_runner=_fake_cli(ws, []), dry_run=True
    )
    assert dry["outcome"] == "dry_run_ok" and not dry["receipt_written"]
    assert not (ws / "materials" / "source" / "source_fetch_receipt.json").exists()
    result = sfr.run_source_fetch(
        workspace=ws, options=sfr.FetchOptions(), cli_runner=_fake_cli(ws, [], fail={"fetch-source-audio"})
    )
    assert result["outcome"] == "partial"
    assert [s["status"] for s in result["steps"]] == ["fetched", "failed", "fetched"]


def test_cli_check_and_init_rights_skeleton(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    ws = _workspace(tmp_path, rights=False)
    assert cli.run(["--workspace", "episodes/ep_fetch", "--check", "--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out)["ready"] is False
    assert cli.run(["--workspace", "episodes/ep_fetch", "--check", "--init-rights-skeleton", "--format", "json"]) == 0
    assert (ws / "rights_manifest.json").is_file()
    payload = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert payload["ready"] is True

    calls: list = []
    monkeypatch.setattr(cli, "_cli_runner", _fake_cli(ws, calls))
    assert cli.run(["--workspace", "episodes/ep_fetch", "--only", "subtitles", "--prefer", "auto"]) == 0
    assert [c[0] for c in calls] == ["fetch-source-subtitles"]
    assert calls[0][1][calls[0][1].index("--material-id") + 1] == "src_subs"
