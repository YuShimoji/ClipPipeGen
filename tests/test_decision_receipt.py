"""SH-11 shared decision recorder: record-decision / verify-decision."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.pipeline import decision_receipt as dr
from src.pipeline.decision_receipt import (
    DecisionError,
    DecisionKind,
    record_decision,
    register_decision_kind,
    verify_decision,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _decision(**overrides) -> dict:
    payload = {
        "verdict": "accept",
        "reviewer": "user:tester",
        "reviewed_at": "2026-12-09T10:00:00+09:00",
        "notes": "watched the full candidate",
    }
    payload.update(overrides)
    return payload


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _candidate(tmp_path: Path, name: str = "candidate.mp4", data: bytes = b"video-bytes") -> Path:
    path = tmp_path / "episodes" / "ep1" / "renders" / "r1" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def _manifest(tmp_path: Path) -> Path:
    path = tmp_path / "episodes" / "ep1" / "renders" / "r1" / "run_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"artifact_id": "r1"}', encoding="utf-8")
    return path


def test_record_binds_subject_sha_and_self_sha_then_verifies_current(tmp_path: Path):
    video = _candidate(tmp_path)
    manifest = _manifest(tmp_path)
    out = tmp_path / "episodes" / "ep1" / "review" / "decisions" / "editorial_001.json"

    result = record_decision(
        kind="editorial",
        decision=_decision(dimensions={"pacing": "pass"}),
        subjects=[
            ("artifact", "episodes/ep1/renders/r1/candidate.mp4"),
            ("manifest", "episodes/ep1/renders/r1/run_manifest.json"),
        ],
        output_path=out,
        base_dir=tmp_path,
    )

    assert result["state"] == "recorded"
    receipt = json.loads(out.read_text(encoding="utf-8"))
    assert receipt["schema_version"] == dr.RECEIPT_SCHEMA_VERSION
    assert receipt["kind"] == "editorial" and receipt["feature_id"] == "ED-19"
    assert receipt["subjects"] == [
        {
            "role": "artifact",
            "path": "episodes/ep1/renders/r1/candidate.mp4",
            "sha256": _sha(video),
            "size_bytes": len(b"video-bytes"),
        },
        {
            "role": "manifest",
            "path": "episodes/ep1/renders/r1/run_manifest.json",
            "sha256": _sha(manifest),
            "size_bytes": manifest.stat().st_size,
        },
    ]
    assert receipt["receipt_self_sha256"] == dr.receipt_self_sha256(receipt)
    assert receipt["boundary"]["grants_other_gates"] is False

    verified = verify_decision(receipt_path=out, base_dir=tmp_path)
    assert verified["state"] == "current"
    assert verified["verdict"] == "accept"
    assert verified["self_integrity"] is True


def test_verify_reports_stale_after_subject_bytes_change(tmp_path: Path):
    video = _candidate(tmp_path)
    out = tmp_path / "receipt.json"
    record_decision(
        kind="editorial",
        decision=_decision(),
        subjects=[("artifact", str(video)), ("manifest", str(_manifest(tmp_path)))],
        output_path=out,
        base_dir=tmp_path,
    )
    video.write_bytes(b"re-rendered")

    verified = verify_decision(receipt_path=out, base_dir=tmp_path)

    assert verified["state"] == "stale"
    assert verified["subjects"][0]["match"] is False
    assert "artifact" in verified["reason"]


def test_existing_receipt_is_never_overwritten(tmp_path: Path):
    video = _candidate(tmp_path)
    out = tmp_path / "receipt.json"
    out.write_text("{}", encoding="utf-8")

    with pytest.raises(DecisionError) as exc:
        record_decision(
            kind="editorial",
            decision=_decision(),
            subjects=[("artifact", str(video)), ("manifest", str(_manifest(tmp_path)))],
            output_path=out,
            base_dir=tmp_path,
        )

    assert exc.value.code == "receipt_exists"
    assert out.read_text(encoding="utf-8") == "{}"


def test_expected_sha_mismatch_is_refused_and_nothing_is_written(tmp_path: Path):
    video = _candidate(tmp_path)
    out = tmp_path / "receipt.json"

    with pytest.raises(DecisionError) as exc:
        record_decision(
            kind="editorial",
            decision=_decision(),
            subjects=[("artifact", str(video)), ("manifest", str(_manifest(tmp_path)))],
            expected_sha256={"artifact": "0" * 64},
            output_path=out,
            base_dir=tmp_path,
        )

    assert exc.value.code == "hash_mismatch"
    assert not out.exists()


def test_expected_sha_match_is_accepted(tmp_path: Path):
    video = _candidate(tmp_path)
    result = record_decision(
        kind="production_render",
        decision=_decision(),
        subjects=[("rendered_video", str(video))],
        expected_sha256={"rendered_video": _sha(video).upper()},
        output_path=tmp_path / "receipt.json",
        base_dir=tmp_path,
    )
    assert result["receipt"]["feature_id"] == "OUT-16"


def test_rights_acceptance_needs_scope_but_pending_rights_values_never_block(tmp_path: Path):
    rights = tmp_path / "rights_manifest.json"
    rights.write_text(
        json.dumps({"compliance_check": {"status": "pending"}, "source_video": {"vod_status": "unknown"}}),
        encoding="utf-8",
    )
    draft = tmp_path / "publish_draft.json"
    draft.write_text(json.dumps({"kind": "clippipegen.publish_draft"}), encoding="utf-8")
    with pytest.raises(DecisionError) as exc:
        record_decision(
            kind="rights_acceptance",
            decision=_decision(),
            subjects=[("rights_manifest", str(rights)), ("publish_draft", str(draft))],
            output_path=tmp_path / "no_scope.json",
            base_dir=tmp_path,
        )
    assert exc.value.code == "invalid_input"

    result = record_decision(
        kind="rights_acceptance",
        decision=_decision(scope="private_upload"),
        subjects=[("rights_manifest", str(rights)), ("publish_draft", str(draft))],
        output_path=tmp_path / "rights_receipt.json",
        base_dir=tmp_path,
    )
    assert result["receipt"]["decision"]["scope"] == "private_upload"


@pytest.mark.parametrize(
    ("kind", "decision", "subjects"),
    [
        ("editorial", _decision(verdict="ship_it"), [("artifact", "x")]),
        ("editorial", _decision(reviewer=" "), [("artifact", "x")]),
        ("editorial", _decision(reviewed_at="2026-12-09 10:00"), [("artifact", "x")]),
        ("editorial", _decision(dimensions={"pacing": "great"}), [("artifact", "x")]),
        ("editorial", _decision(scope="private_upload"), [("artifact", "x")]),
        ("editorial", {**_decision(), "approved_by_ai": True}, [("artifact", "x")]),
        ("editorial", _decision(), [("evidence", "x")]),
        ("editorial", _decision(), [("artifact", "x")]),  # ED-19 needs the run manifest too
        ("unknown_kind", _decision(), [("artifact", "x")]),
    ],
)
def test_input_that_cannot_form_a_receipt_is_refused(tmp_path: Path, kind, decision, subjects):
    (tmp_path / "x").write_bytes(b"x")
    with pytest.raises(DecisionError) as exc:
        record_decision(
            kind=kind,
            decision=decision,
            subjects=subjects,
            output_path=tmp_path / "r.json",
            base_dir=tmp_path,
        )
    assert exc.value.code in {"invalid_input", "unknown_kind"}
    assert not (tmp_path / "r.json").exists()


def test_tampered_receipt_is_invalid(tmp_path: Path):
    video = _candidate(tmp_path)
    out = tmp_path / "receipt.json"
    record_decision(
        kind="editorial",
        decision=_decision(),
        subjects=[("artifact", str(video)), ("manifest", str(_manifest(tmp_path)))],
        output_path=out,
        base_dir=tmp_path,
    )
    receipt = json.loads(out.read_text(encoding="utf-8"))
    receipt["decision"]["verdict"] = "reject"
    out.write_text(json.dumps(receipt), encoding="utf-8")

    assert verify_decision(receipt_path=out, base_dir=tmp_path)["state"] == "invalid"


def test_lanes_can_register_their_own_kind(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(dr, "_KINDS", dict(dr._KINDS))
    register_decision_kind(
        DecisionKind(
            kind="thumbnail_final",
            feature_id="TH-03",
            description="test kind",
            verdicts=("accept", "reject"),
            required_roles=("thumbnail_png",),
        )
    )
    with pytest.raises(DecisionError):
        register_decision_kind(DecisionKind(kind="thumbnail_final", feature_id="X", description="", verdicts=("a",)))

    png = tmp_path / "thumb.png"
    png.write_bytes(b"png")
    result = record_decision(
        kind="thumbnail_final",
        decision=_decision(),
        subjects=[("thumbnail_png", str(png))],
        output_path=tmp_path / "t.json",
        base_dir=tmp_path,
    )
    assert result["receipt"]["feature_id"] == "TH-03"


def _cli(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv.pop(1)); from src.cli.main import main; raise SystemExit(main())", str(REPO_ROOT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_cli_record_then_verify_exit_codes(tmp_path: Path):
    video = _candidate(tmp_path)
    rel = "episodes/ep1/renders/r1/candidate.mp4"
    receipt = "episodes/ep1/review/decisions/render.json"

    recorded = _cli(
        "record-decision",
        "--kind", "production_render",
        "--decision-inline", json.dumps(_decision(verdict="bounded_repair", notes="fix caption 3")),
        "--subject", f"rendered_video={rel}",
        "--output", receipt,
        "--format", "json",
        cwd=tmp_path,
    )
    assert recorded.returncode == 0, recorded.stdout + recorded.stderr
    assert json.loads(recorded.stdout)["receipt"]["decision"]["verdict"] == "bounded_repair"

    again = _cli(
        "record-decision",
        "--kind", "production_render",
        "--decision-inline", json.dumps(_decision()),
        "--subject", f"rendered_video={rel}",
        "--output", receipt,
        "--format", "json",
        cwd=tmp_path,
    )
    assert again.returncode == 1
    assert json.loads(again.stdout)["code"] == "receipt_exists"

    assert _cli("verify-decision", "--receipt", receipt, cwd=tmp_path).returncode == 0
    video.write_bytes(b"changed")
    stale = _cli("verify-decision", "--receipt", receipt, "--format", "json", cwd=tmp_path)
    assert stale.returncode == 1
    assert json.loads(stale.stdout)["state"] == "stale"
    assert _cli("verify-decision", "--receipt", "missing.json", cwd=tmp_path).returncode == 2
