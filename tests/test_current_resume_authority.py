from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME_PATH = ROOT / "CONTINUATION.md"
HANDOFF_PATH = ROOT / "docs" / "CURRENT_HANDOFF.md"
ALIGNED_FIELDS = (
    "current_slice",
    "active_branch",
    "upstream_branch",
    "remote_tracking_ref",
    "remote_handoff_status",
    "local_upstream_configuration",
    "decision_recorder_revision",
    "decision_recording_status",
    "decision_receipt_available",
    "active_artifact",
    "human_entrypoint",
    "portable_entrypoint",
    "local_artifact_role",
    "local_artifact_available",
    "cross_machine_resume_class",
    "review_status",
    "base_main_revision",
    "implementation_revision",
    "artifact_output_sha256",
    "artifact_package_tree_digest_sha256",
    "artifact_manifest_self_sha256",
    "package_validation_status",
    "focused_test_status",
    "full_suite_status",
    "human_review_pending",
    "rights_approval",
    "production_acceptance",
    "public_use",
    "monetized_use",
    "upload_attempted",
    "upstream_parity",
    "remote_code_complete",
    "decision_required",
    "next_review_due",
    "next_action",
)


def _parse_frontmatter(text: str) -> tuple[dict[str, str], int]:
    text = text.removeprefix("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0] != "---":
        raise AssertionError("resume surface is missing opening frontmatter")

    try:
        closing_index = lines.index("---", 1)
    except ValueError as exc:
        raise AssertionError("resume surface is missing closing frontmatter") from exc

    metadata: dict[str, str] = {}
    for line in lines[1:closing_index]:
        if not line or line[0].isspace() or ":" not in line:
            continue
        key, raw_value = line.split(":", 1)
        value = raw_value.strip().strip("\"'")
        metadata[key.strip()] = "" if value == "null" else value

    body_offset = sum(len(line) + 1 for line in lines[: closing_index + 1])
    return metadata, body_offset


def _authority_errors(runtime_text: str, handoff_text: str) -> list[str]:
    runtime, _ = _parse_frontmatter(runtime_text)
    handoff, _ = _parse_frontmatter(handoff_text)
    errors: list[str] = []

    if runtime.get("current_slice") != "ED-13":
        errors.append(f"runtime_current_slice={runtime.get('current_slice', '')}")
    if runtime.get("active_artifact") != "clip-s2-subaru-evidence-linked-comparison-v1-002":
        errors.append(f"runtime_active_artifact={runtime.get('active_artifact', '')}")

    expected_runtime_values = {
        "active_branch": "codex/s2-evidence-linked-comparison-v1",
        "base_main_revision": "40fe3fbdf13631948d03641e33325e7f01ed9e56",
        "implementation_revision": "3e6ebb9947e7f87520a974a63bc2139d42317c0f",
        "artifact_output_sha256": (
            "a959dc50a0b1b36d37644195fab9105403afdbc7e5f60dfc42ca90c70c72d00f"
        ),
        "artifact_package_tree_digest_sha256": (
            "ea2e6cb359325210ed2e1f267d5f3a0b9f6ca22d31b229cbe8b569a24b508090"
        ),
        "artifact_manifest_self_sha256": (
            "4eda3d7f01a4fc1abc4c1d863a03d5dec2b061d3708149ba00259515d51b5479"
        ),
        "package_validation_status": (
            "historical_source_host_passed_current_checkout_package_missing"
        ),
        "focused_test_status": (
            "decision_recorder_and_s2_s1_contracts_20_passed"
        ),
        "full_suite_status": (
            "current_checkout_702_passed_after_authority_and_predecessor_gate_repair"
        ),
        "human_review_pending": "true",
        "rights_approval": "not_granted",
        "production_acceptance": "false",
        "public_use": "false",
        "monetized_use": "false",
        "upload_attempted": "false",
        "upstream_branch": "origin/codex/s2-evidence-linked-comparison-v1",
        "remote_tracking_ref": "origin/codex/s2-evidence-linked-comparison-v1",
        "remote_handoff_status": "pushed_and_fetch_readback_verified",
        "local_upstream_configuration": "configured_for_origin_tracking_branch",
        "decision_recorder_revision": (
            "536458105e22b1ece5cdef1d83b39a88678d9266"
        ),
        "decision_recording_status": (
            "exact_artifact_bound_cli_ready_human_input_pending"
        ),
        "decision_receipt_available": "false",
        "upstream_parity": "0 0",
        "remote_code_complete": "true",
        "human_entrypoint": "",
        "local_artifact_available": "false",
        "local_artifact_role": (
            "missing_on_current_checkout_private_transfer_or_source_recovery_required"
        ),
        "decision_required": "human_editorial_verdict_on_exact_evidence_linked_comparison",
        "next_review_due": "restore_exact_s2_review_artifact_before_human_review",
        "next_action": (
            "restore_exact_s2_review_package_then_obtain_human_editorial_verdict"
        ),
    }
    for field, expected in expected_runtime_values.items():
        if runtime.get(field, "") != expected:
            errors.append(f"runtime_{field}={runtime.get(field, '')}!={expected}")

    for field in ALIGNED_FIELDS:
        if runtime.get(field, "") != handoff.get(field, ""):
            errors.append(
                f"surface_mismatch_{field}="
                f"{runtime.get(field, '')}!={handoff.get(field, '')}"
            )

    return errors


def test_current_resume_surfaces_are_aligned() -> (
    None
):
    runtime = RUNTIME_PATH.read_text(encoding="utf-8")
    handoff = HANDOFF_PATH.read_text(encoding="utf-8")

    assert _authority_errors(runtime, handoff) == []


def test_s2_resume_rejects_stale_remote_sync_state() -> None:
    runtime = RUNTIME_PATH.read_text(encoding="utf-8")
    handoff = HANDOFF_PATH.read_text(encoding="utf-8")
    stale_runtime = (
        runtime.replace(
            "active_branch: codex/s2-evidence-linked-comparison-v1",
            "active_branch: codex/stale-s2",
            1,
        )
        .replace(
            "upstream_parity: 0 0",
            "upstream_parity: divergent",
            1,
        )
        .replace(
            "remote_code_complete: true",
            "remote_code_complete: false",
            1,
        )
    )

    errors = _authority_errors(stale_runtime, handoff)

    assert any(error.startswith("runtime_active_branch=") for error in errors)
    assert any(error.startswith("runtime_upstream_parity=") for error in errors)
    assert any(
        error.startswith("runtime_remote_code_complete=")
        for error in errors
    )
    assert any(error.startswith("surface_mismatch_active_branch=") for error in errors)


def test_runtime_handoff_portability_role_disagreement_fails_semantic_check() -> None:
    runtime = RUNTIME_PATH.read_text(encoding="utf-8")
    handoff = HANDOFF_PATH.read_text(encoding="utf-8").replace(
        "local_artifact_role: missing_on_current_checkout_private_transfer_or_source_recovery_required",
        "local_artifact_role: stale_review_target",
        1,
    )

    errors = _authority_errors(runtime, handoff)

    assert any(
        error.startswith("surface_mismatch_local_artifact_role=") for error in errors
    )


def test_runtime_handoff_package_status_disagreement_fails_semantic_check() -> None:
    runtime = RUNTIME_PATH.read_text(encoding="utf-8")
    handoff = HANDOFF_PATH.read_text(encoding="utf-8").replace(
        "package_validation_status: historical_source_host_passed_current_checkout_package_missing",
        "package_validation_status: failed",
        1,
    )

    errors = _authority_errors(runtime, handoff)

    assert any(
        error.startswith("surface_mismatch_package_validation_status=")
        for error in errors
    )
