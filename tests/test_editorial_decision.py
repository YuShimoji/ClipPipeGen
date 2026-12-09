"""ED-19: editorial verdicts bind to the exact video and its run manifest."""

from __future__ import annotations

import hashlib
import json
import shlex
from pathlib import Path

import pytest

from src.cli import build_real_video as cli_build_real_video
from src.cli.main import main
from src.pipeline.decision_receipt import DecisionError, record_decision, verify_decision
from src.pipeline.editorial_decision import (
    EDITORIAL_DIMENSIONS,
    EditorialDecisionError,
    decision_template,
    editorial_subjects,
    record_decision_command,
)


def _output(tmp_path: Path, *, video: bytes = b"rendered-video", edit_pack: bool = True) -> Path:
    folder = tmp_path / "renders" / "clip-ed-test-v1-001"
    folder.mkdir(parents=True)
    (folder / "final_video.mp4").write_bytes(video)
    if edit_pack:
        (folder / "edit_pack.json").write_text('{"selected_cut_ids": ["cut_001"]}', encoding="utf-8")
    manifest = {
        "artifact_id": "clip-ed-test-v1-001",
        "final_video": {
            "path": "final_video.mp4",
            "sha256": hashlib.sha256(b"rendered-video").hexdigest(),
        },
    }
    (folder / "run_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def _decision(**overrides) -> dict:
    payload = {
        "verdict": "accept",
        "reviewer": "user:tester",
        "reviewed_at": "2026-12-09T10:00:00+09:00",
        "notes": "watched the whole candidate",
        "dimensions": {name: "pass" for name in EDITORIAL_DIMENSIONS},
    }
    payload.update(overrides)
    return payload


def test_subjects_come_from_the_run_manifest(tmp_path: Path) -> None:
    folder = _output(tmp_path)
    info = editorial_subjects(folder)
    assert info["artifact_id"] == "clip-ed-test-v1-001"
    assert [role for role, _ in info["subjects"]] == ["artifact", "manifest", "edit_pack"]
    assert info["expected_sha256"] == {"artifact": hashlib.sha256(b"rendered-video").hexdigest()}
    assert info["receipt_path"] == tmp_path / "renders" / "decisions" / "editorial_clip-ed-test-v1-001.json"


def test_verdict_binds_video_manifest_and_edit_pack_then_goes_stale(tmp_path: Path) -> None:
    folder = _output(tmp_path)
    info = editorial_subjects(folder)
    record_decision(
        kind="editorial",
        decision=_decision(),
        subjects=info["subjects"],
        expected_sha256=info["expected_sha256"],
        output_path=info["receipt_path"],
        base_dir=tmp_path,
    )
    assert verify_decision(receipt_path=info["receipt_path"], base_dir=tmp_path)["state"] == "current"

    (folder / "edit_pack.json").write_text('{"selected_cut_ids": []}', encoding="utf-8")
    verified = verify_decision(receipt_path=info["receipt_path"], base_dir=tmp_path)
    assert verified["state"] == "stale"
    assert "edit_pack" in verified["reason"]


def test_video_that_no_longer_matches_its_manifest_cannot_be_recorded(tmp_path: Path) -> None:
    folder = _output(tmp_path, video=b"re-encoded-after-manifest")
    info = editorial_subjects(folder)
    with pytest.raises(DecisionError) as exc:
        record_decision(
            kind="editorial",
            decision=_decision(),
            subjects=info["subjects"],
            expected_sha256=info["expected_sha256"],
            output_path=info["receipt_path"],
            base_dir=tmp_path,
        )
    assert exc.value.code == "hash_mismatch"
    assert not info["receipt_path"].exists()


def test_editorial_kind_requires_the_manifest(tmp_path: Path) -> None:
    folder = _output(tmp_path)
    with pytest.raises(DecisionError, match="manifest"):
        record_decision(
            kind="editorial",
            decision=_decision(),
            subjects=[("artifact", folder / "final_video.mp4")],
            output_path=tmp_path / "r.json",
            base_dir=tmp_path,
        )


@pytest.mark.parametrize("content", [None, "not json", '{"final_video": {"path": "x.mp4"}}'])
def test_output_without_a_usable_manifest_is_refused(tmp_path: Path, content: str | None) -> None:
    folder = tmp_path / "out"
    folder.mkdir()
    if content is not None:
        (folder / "run_manifest.json").write_text(content, encoding="utf-8")
    with pytest.raises(EditorialDecisionError):
        editorial_subjects(folder)


def test_template_placeholders_never_form_a_receipt(tmp_path: Path) -> None:
    folder = _output(tmp_path)
    info = editorial_subjects(folder)
    template = decision_template()
    assert sorted(template["dimensions"]) == sorted(EDITORIAL_DIMENSIONS)
    with pytest.raises(DecisionError):
        record_decision(
            kind="editorial",
            decision=template,
            subjects=info["subjects"],
            output_path=info["receipt_path"],
            base_dir=tmp_path,
        )


def test_generated_command_records_through_the_cli(tmp_path: Path) -> None:
    folder = _output(tmp_path, edit_pack=False)
    decision_path = tmp_path / "decision.json"
    decision_path.write_text(json.dumps(_decision(verdict="bounded_repair")), encoding="utf-8")

    argv = shlex.split(record_decision_command(folder, str(decision_path).replace("\\", "/")))
    assert argv[:5] == ["uv", "run", "python", "-m", "src.cli.main"]
    assert main(argv[5:] + ["--base-dir", str(tmp_path)]) == 0

    receipt_path = tmp_path / "renders" / "decisions" / "editorial_clip-ed-test-v1-001.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    assert receipt["feature_id"] == "ED-19"
    assert [s["role"] for s in receipt["subjects"]] == ["artifact", "manifest"]
    assert receipt["decision"]["verdict"] == "bounded_repair"
    assert main(["verify-decision", "--receipt", str(receipt_path), "--base-dir", str(tmp_path)]) == 0


def test_build_real_video_prints_the_record_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    folder = _output(tmp_path)
    monkeypatch.setattr(
        cli_build_real_video,
        "build_real_video",
        lambda **_: {
            "state": "ready",
            "source_identity": "local:test",
            "duration_seconds": 10.0,
            "cut_count": 1,
            "output_dir": folder,
            "final_video": folder / "final_video.mp4",
            "review_index": folder / "review" / "index.html",
        },
    )
    code = cli_build_real_video.run(
        ["--source", str(tmp_path / "s.mp4"), "--output-dir", str(folder), "--format", "json"]
    )
    assert code == 0
    command = json.loads(capsys.readouterr().out)["record_decision_command"]
    assert "--kind editorial" in command and "--expect-sha256 artifact=" in command
