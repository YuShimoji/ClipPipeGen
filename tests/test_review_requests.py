"""Review requests that never stop the work: Drive copy required, provisional verdicts, overturns."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.pipeline.decision_receipt import record_decision
from src.pipeline.review_requests import (
    ReviewRequestError,
    attach_review_copy,
    build_status,
    open_request,
    withdraw_request,
)

EP = "episodes/ep1"


@pytest.fixture()
def base(tmp_path: Path) -> Path:
    (tmp_path / EP / "renders" / "out_a").mkdir(parents=True)
    (tmp_path / EP / "renders" / "out_a" / "rendered_video.mp4").write_bytes(b"video-a")
    (tmp_path / "drive").mkdir()
    return tmp_path


SUBJECT = f"{EP}/renders/out_a/rendered_video.mp4"


def _open(base: Path, **kw):
    args = dict(episode_dir=EP, base_dir=base, subject_path=SUBJECT, question="全編を見て判定", kind="production_render",
                options=["accept", "reject"], opened_by="claude-code")
    args.update(kw)
    return open_request(**args)


def _status(base: Path, **kw):
    return build_status(base / EP, base, **kw)


def _decide(base: Path, verdict: str, name: str = "d.json") -> None:
    record_decision(
        kind="production_render",
        decision={"verdict": verdict, "reviewer": "user:test", "reviewed_at": "2026-12-19T00:00:00Z", "notes": ""},
        subjects=[("rendered_video", SUBJECT)],
        output_path=base / EP / "review" / "decisions" / name,
        base_dir=base,
    )


def test_request_without_a_drive_copy_is_void_but_work_proceeds_on_the_provisional_verdict(base: Path) -> None:
    _open(base, provisional="accept", blocks=["単位4の試写"])
    st = _status(base)
    assert st["ask_now"] == [] and st["void"] == [{"request_id": "rq_001", "why": "void_no_review_copy"}]
    assert st["proceeding_on_provisional"] == ["rq_001"] and st["blocking"] == []

    (base / "drive" / "copy.mp4").write_bytes(b"video-a")
    attach_review_copy(episode_dir=EP, base_dir=base, request_id="rq_001", copy_path=base / "drive" / "copy.mp4", drive_locator="マイドライブ/ClipPipeGen/out_a.mp4")
    st = _status(base)
    assert st["ask_now"] == ["rq_001"] and st["void"] == []
    assert st["requests"][0]["review_copy"] == "マイドライブ/ClipPipeGen/out_a.mp4"


def test_wrong_drive_copy_is_refused(base: Path) -> None:
    _open(base)
    (base / "drive" / "copy.mp4").write_bytes(b"something else")
    with pytest.raises(ReviewRequestError) as err:
        attach_review_copy(episode_dir=EP, base_dir=base, request_id="rq_001", copy_path=base / "drive" / "copy.mp4", drive_locator="x")
    assert err.value.code == "copy_mismatch"


def test_request_without_provisional_blocks_and_changed_subject_voids_it(base: Path) -> None:
    _open(base)
    assert _status(base)["blocking"] == ["rq_001"]
    (base / SUBJECT).write_bytes(b"video-a2")  # the editor re-rendered: the old question no longer matters
    st = _status(base)
    assert st["void"] == [{"request_id": "rq_001", "why": "void_subject_changed"}] and st["blocking"] == []


def test_answer_matching_or_overturning_the_provisional(base: Path) -> None:
    _open(base, provisional="accept", blocks=["サムネ", "試写版"])
    _decide(base, "reject")
    st = _status(base)
    assert st["requests"][0]["state"] == "answered" and st["requests"][0]["effective_verdict"] == "reject"
    assert st["overturned"] == [{"request_id": "rq_001", "provisional": "accept", "verdict": "reject", "redo": ["サムネ", "試写版"]}]
    assert st["proceeding_on_provisional"] == []


def test_required_request_is_reminded_after_the_wait_and_withdrawn_is_not_asked(base: Path) -> None:
    _open(base, required=True, remind_after_days=2)
    (base / "drive" / "copy.mp4").write_bytes(b"video-a")
    attach_review_copy(episode_dir=EP, base_dir=base, request_id="rq_001", copy_path=base / "drive" / "copy.mp4", drive_locator="d")
    later = datetime.now(timezone.utc) + timedelta(days=3)
    assert _status(base, now=later)["remind"] == ["rq_001"]
    assert _status(base)["remind"] == []
    withdraw_request(episode_dir=EP, base_dir=base, request_id="rq_001", reason="別版で判定する", by="user:test")
    assert _status(base, now=later)["ask_now"] == []


def test_provisional_must_be_one_of_the_options(base: Path) -> None:
    with pytest.raises(ReviewRequestError):
        _open(base, provisional="maybe")


def test_request_with_a_provisional_verdict_expires_instead_of_dragging_on(base: Path) -> None:
    _open(base, provisional="accept")
    (base / "drive" / "copy.mp4").write_bytes(b"video-a")
    attach_review_copy(episode_dir=EP, base_dir=base, request_id="rq_001", copy_path=base / "drive" / "copy.mp4", drive_locator="d")
    assert _status(base)["ask_now"] == ["rq_001"]
    later = datetime.now(timezone.utc) + timedelta(days=1, minutes=1)
    st = _status(base, now=later)
    assert st["ask_now"] == [] and st["expired"] == ["rq_001"]
    assert st["requests"][0]["effective_verdict"] == "accept" and st["blocking"] == []
    _decide(base, "reject")  # a late real verdict still counts and overturns
    assert _status(base, now=later)["overturned"][0]["verdict"] == "reject"
