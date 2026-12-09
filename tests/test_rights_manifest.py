"""CR-01: rights_manifest の最小テスト。

testing policy: positive 1 + critical negatives 数個。網羅率を目的にしない。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from src.pipeline.rights_manifest import (
    assert_compliance_passed,
    build_skeleton,
    compute_manifest_content_sha256,
    evaluate_compliance_auto_fail,
    evaluate_compliance_binding,
    set_compliance_status,
    validate_rights_manifest,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _hololive_passable() -> dict:
    """review notes が出ない最小 manifest。"""
    m = build_skeleton("ep_test_001")
    m["source_video"].update(
        url="https://www.youtube.com/watch?v=AAA",
        title="t",
        channel="c",
        channel_id="UC0001",
        vod_status="public",
    )
    m["talents"] = [
        {
            "name": "TestTalent",
            "agency": "hololive",
            "guideline_url": "https://www.hololive.tv/terms",
            "guideline_version_checked_at": "2026-05-06",
        }
    ]
    return m


# --- positive ---


def test_skeleton_passes_basic_validation_after_minimum_fill():
    m = _hololive_passable()
    issues = validate_rights_manifest(m)
    assert issues == [], [i.to_dict() for i in issues]


# --- critical negatives ---


def test_validation_detects_empty_talents():
    m = _hololive_passable()
    m["talents"] = []
    issues = validate_rights_manifest(m)
    assert any(i.code == "TALENTS_EMPTY" for i in issues)


def test_review_note_when_vod_is_members_only():
    m = _hololive_passable()
    m["source_video"]["vod_status"] = "members_only"
    notes = evaluate_compliance_auto_fail(m)
    assert any(i.code == "VOD_STATUS_REVIEW" for i in notes)


def test_review_note_when_third_party_ip_not_permitted():
    m = _hololive_passable()
    m["third_party_ip"] = [
        {"kind": "music", "name": "X", "rights_holder": "Y", "permitted": False}
    ]
    notes = evaluate_compliance_auto_fail(m)
    assert any(i.code == "THIRD_PARTY_IP_REVIEW" for i in notes)


def test_set_compliance_passed_keeps_review_notes_as_warnings():
    m = _hololive_passable()
    m["source_video"]["vod_status"] = "private"
    updated = set_compliance_status(m, status="passed", checked_by="user:tester")
    assert updated["compliance_check"]["status"] == "passed"
    assert any(
        w["code"] == "VOD_STATUS_REVIEW"
        for w in updated["compliance_check"]["warnings"]
    )


def test_set_compliance_passed_succeeds_when_clean():
    m = _hololive_passable()
    updated = set_compliance_status(m, status="passed", checked_by="user:tester")
    assert updated["compliance_check"]["status"] == "passed"
    assert updated["compliance_check"]["checked_by"] == "user:tester"
    assert updated["compliance_check"]["checked_at"]
    # legacy compatibility helper is a no-op
    assert_compliance_passed(updated)


def test_assert_compliance_passed_is_legacy_noop_when_pending():
    m = _hololive_passable()  # status=pending by default
    assert_compliance_passed(m)


def test_hololive_talent_with_unrelated_guideline_url_is_flagged():
    m = _hololive_passable()
    m["talents"][0]["guideline_url"] = "https://example.com/random"
    issues = validate_rights_manifest(m)
    assert any(i.code == "TALENT_HOLOLIVE_GUIDELINE_URL" for i in issues)


# --- CLI smoke (subprocess, but lightweight) ---


def test_cli_init_episode_and_validate_roundtrip(tmp_path: Path):
    env_args = {"cwd": str(REPO_ROOT)}
    episode_root = tmp_path / "episodes"
    init = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.cli.main",
            "init-episode",
            "--episode-id",
            "ep_smoke_001",
            "--root",
            str(episode_root),
        ],
        capture_output=True,
        text=True,
        **env_args,
    )
    assert init.returncode == 0, init.stderr
    manifest_path = episode_root / "ep_smoke_001" / "rights_manifest.json"
    assert manifest_path.exists()

    # validate the freshly created skeleton: schema is incomplete (empty talents),
    # so we expect non-zero exit and at least one TALENTS_EMPTY issue.
    val = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.cli.main",
            "validate-rights",
            "--rights-manifest",
            str(manifest_path),
            "--format",
            "json",
        ],
        capture_output=True,
        text=True,
        **env_args,
    )
    assert val.returncode == 1
    payload = json.loads(val.stdout)
    assert payload["schema_ok"] is False
    assert any(i["code"] == "TALENTS_EMPTY" for i in payload["schema_issues"])


# --- compliance_check content binding (readback, non-blocking) ---


def test_set_compliance_binds_current_manifest_content():
    m = _hololive_passable()
    updated = set_compliance_status(m, status="passed", checked_by="user:tester")
    cc = updated["compliance_check"]
    assert cc["content_sha256"] == compute_manifest_content_sha256(m)
    assert evaluate_compliance_binding(updated)["state"] == "current"
    assert validate_rights_manifest(updated) == []


def test_editing_manifest_after_passed_marks_binding_stale_without_blocking():
    m = _hololive_passable()
    updated = set_compliance_status(m, status="passed", checked_by="user:tester")
    updated["third_party_ip"] = [
        {"kind": "music", "name": "BGM", "rights_holder": "x", "permitted": True}
    ]
    binding = evaluate_compliance_binding(updated)
    assert binding["state"] == "stale"
    notes = evaluate_compliance_auto_fail(updated)
    assert any(n.code == "COMPLIANCE_BINDING_STALE" for n in notes)
    # still a readback: re-recording works and becomes current again
    again = set_compliance_status(updated, status="passed", checked_by="user:tester")
    assert evaluate_compliance_binding(again)["state"] == "current"
    assert not any(
        w["code"] == "COMPLIANCE_BINDING_STALE"
        for w in again["compliance_check"]["warnings"]
    )


def test_binding_ignores_updated_at_and_key_order():
    m = _hololive_passable()
    updated = set_compliance_status(m, status="failed", checked_by="user:tester")
    reordered = dict(reversed(list(updated.items())))
    reordered["updated_at"] = "2099-01-01T00:00:00+00:00"
    assert evaluate_compliance_binding(reordered)["state"] == "current"


def test_legacy_record_without_hash_is_unbound_and_pending_not_applicable():
    m = _hololive_passable()
    assert evaluate_compliance_binding(m)["state"] == "not_applicable"
    legacy = set_compliance_status(m, status="passed", checked_by="user:tester")
    del legacy["compliance_check"]["content_sha256"]
    assert evaluate_compliance_binding(legacy)["state"] == "unbound"
    assert validate_rights_manifest(legacy) == []


def test_passed_on_schema_invalid_manifest_is_recorded_with_warning():
    m = build_skeleton("ep_test_002")  # empty source_video / talents
    updated = set_compliance_status(m, status="passed", checked_by="user:tester")
    assert updated["compliance_check"]["status"] == "passed"
    codes = [w["code"] for w in updated["compliance_check"]["warnings"]]
    assert "MANIFEST_SCHEMA_INVALID_AT_CHECK" in codes


def test_malformed_content_sha256_is_schema_issue():
    m = _hololive_passable()
    updated = set_compliance_status(m, status="passed", checked_by="user:tester")
    updated["compliance_check"]["content_sha256"] = "XYZ"
    issues = validate_rights_manifest(updated)
    assert any(i.code == "COMPLIANCE_CONTENT_SHA256_INVALID" for i in issues)
