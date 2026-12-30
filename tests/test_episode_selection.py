"""Development unit 1: adopted media → use → output → review target identity."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from src.pipeline.decision_receipt import record_decision
from src.pipeline.episode_pack import build_episode_pack, validate_episode_pack
from src.pipeline.episode_selection import (
    SelectionError,
    adopt_media,
    build_selection_status,
    render_selected_output,
    reselect_version,
)
from src.pipeline.episode_status import build_episode_status

EP = "episodes/ep1"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _register(base: Path, material_id: str, kind: str, data: bytes) -> None:
    ep = base / EP
    folder = ep / "materials" / material_id
    folder.mkdir(parents=True, exist_ok=True)
    name = "source_video.mp4" if kind == "source_video" else "source.wav"
    (folder / name).write_bytes(data)
    ledger_path = ep / "material_ledger.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8")) if ledger_path.is_file() else {"materials": []}
    ledger["materials"].append(
        {
            "id": material_id,
            "kind": kind,
            "file_path": f"{EP}/materials/{material_id}/{name}",
            "hash_sha256": _sha(data),
            "byte_size": len(data),
            "registered_at": "2026-12-15T00:00:00+00:00",
        }
    )
    ledger_path.write_text(json.dumps(ledger), encoding="utf-8")


def _fake_render(base: Path, *, content: bytes = b"render", code: int = 0, during=None):
    def render(pinned, output_id):
        out = base / EP / "renders" / output_id
        if during:
            during()
        (out / "rendered_video.mp4").write_bytes(content + output_id.encode())
        receipt = {
            "status": "succeeded" if code == 0 else "failed",
            "input": {
                "source_video": {"sha256": pinned["media"]["video"]["sha256"]},
                "source_audio": {"sha256": pinned["media"]["audio"]["sha256"]},
            },
        }
        (out / "render_receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
        return code

    return render


@pytest.fixture()
def base(tmp_path: Path) -> Path:
    ep = tmp_path / EP
    ep.mkdir(parents=True)
    (ep / "edit_pack.json").write_text('{"cut_candidates": []}', encoding="utf-8")
    _register(tmp_path, "vid_a", "source_video", b"video-A")
    _register(tmp_path, "aud_a", "source_audio", b"audio-A")
    return tmp_path


def _adopt(base: Path, video: str, audio: str, **kw):
    return adopt_media(episode_dir=EP, base_dir=base, video_material_id=video, audio_material_id=audio, adopted_by="user:test", **kw)


def _render(base: Path, output_id: str, **kw):
    return render_selected_output(episode_dir=EP, base_dir=base, output_id=output_id, render_fn=_fake_render(base, **kw))


def _status(base: Path) -> dict:
    return build_selection_status(base / EP, base)


def test_unadopted_episode_is_unverified_and_never_picks_by_ledger_order(base: Path) -> None:
    status = _status(base)
    assert status["state"] == "unverified"
    assert {m["material_id"] for m in status["unadopted_materials"]} == {"vid_a", "aud_a"}
    stages = {s["id"]: s for s in build_episode_status(episode_dir=EP, base_dir=base)["pipeline"]["stages"]}
    assert stages["source_media"]["state"] == "manual_needed"
    assert stages["source_media"]["adopted"] == {"version_id": None}


def test_adopt_render_register_b_then_adopt_b_then_reselect_a(base: Path) -> None:
    first = _adopt(base, "vid_a", "aud_a", reason="A を採用")
    assert first["version"]["version_id"] == "sel_0001"
    assert _status(base)["state"] == "manual_needed"

    out_a = _render(base, "out_a")
    assert out_a["state"] == "current"
    status = _status(base)
    assert status["current_output"]["output_id"] == "out_a"
    assert status["current_review_target"] == {"review_id": "review_out_a", "title_version": None, "image_version": None, "output_id": "out_a"}
    assert status["current_version"]["uses"][0]["use_id"] == "use_001"

    # A decision and a publish draft both point at A's exact bytes.
    a_path = status["current_output"]["path"]
    record_decision(
        kind="production_render",
        decision={"verdict": "accept", "reviewer": "user:test", "reviewed_at": "2026-12-15T00:00:00Z", "notes": ""},
        subjects=[("rendered_video", a_path)],
        output_path=base / EP / "review" / "decisions" / "render_a.json",
        base_dir=base,
    )
    (base / EP / "publish_draft.json").write_text(
        json.dumps({"media": {"path": a_path, "sha256": status["current_output"]["sha256"]}}), encoding="utf-8"
    )

    # Registering B only keeps A current.
    _register(base, "vid_b", "source_video", b"video-B")
    _register(base, "aud_b", "source_audio", b"audio-B")
    status = _status(base)
    assert status["current_version_id"] == "sel_0001"
    assert status["current_output"]["output_id"] == "out_a"
    assert {m["material_id"] for m in status["unadopted_materials"]} == {"vid_b", "aud_b"}
    full = build_episode_status(episode_dir=EP, base_dir=base)
    assert [d["target"] for d in full["decisions"]] == ["current_output"]

    # The impact is shown before adopting B; the dry run writes nothing.
    preview = _adopt(base, "vid_b", "aud_b", dry_run=True)
    assert preview["written"] is False
    assert preview["impact"]["current_output_leaves"]["output_id"] == "out_a"
    assert preview["impact"]["current_output_after"] is None
    assert preview["impact"]["decisions_no_longer_current"] == ["episodes/ep1/review/decisions/render_a.json"]
    assert preview["impact"]["publish_draft_leaves"] is True
    assert _status(base)["current_version_id"] == "sel_0001"

    _adopt(base, "vid_b", "aud_b", reason="B に差し替え")
    status = _status(base)
    assert status["current_version_id"] == "sel_0002"
    assert status["current_version"]["changed_roles"] == ["video", "audio"]
    assert status["current_output"] is None
    assert status["history"]["outputs"][0]["output_id"] == "out_a"
    assert "sel_0001" in status["history"]["outputs"][0]["why_not_current"]
    full = build_episode_status(episode_dir=EP, base_dir=base)
    stages = {s["id"]: s for s in full["pipeline"]["stages"]}
    assert stages["render"]["state"] == "missing" and stages["render"]["evidence"] == []
    assert stages["publish_draft"]["state"] == "blocked"
    assert "not the current output" in stages["publish_draft"]["detail"]
    assert [d["target"] for d in full["decisions"]] == ["history_output"]
    # A's video still opens from history, byte-identical.
    assert (base / status["history"]["outputs"][0]["path"]).read_bytes() == b"renderout_a"

    _render(base, "out_b")
    assert _status(base)["current_output"]["output_id"] == "out_b"

    # Reselecting A branches a new version from sel_0001 and reopens A's output.
    again = reselect_version(episode_dir=EP, base_dir=base, version_id="sel_0001", selected_by="user:test", reason="A に戻す")
    assert again["impact"]["current_output_leaves"]["output_id"] == "out_b"
    assert again["impact"]["current_output_after"]["output_id"] == "out_a"
    status = _status(base)
    assert status["current_version"]["version_id"] == "sel_0003"
    assert status["current_version"]["parent"] == "sel_0002"
    assert status["current_version"]["branched_from"] == "sel_0001"
    assert status["current_output"]["output_id"] == "out_a"
    assert [v["version_id"] for v in status["history"]["versions"]] == ["sel_0002", "sel_0001"]

    # Save and resume: a fresh read reproduces the same state from disk only.
    assert build_selection_status(base / EP, base)["current_output"]["sha256"] == status["current_output"]["sha256"]


def test_same_size_change_of_current_output_drops_it(base: Path) -> None:
    _adopt(base, "vid_a", "aud_a")
    _render(base, "out_a")
    video = base / _status(base)["current_output"]["path"]
    data = video.read_bytes()
    stat = video.stat()
    video.write_bytes(b"X" * len(data))
    os.utime(video, ns=(stat.st_atime_ns, stat.st_mtime_ns))  # even with the old timestamp
    status = _status(base)
    assert status["current_output"] is None
    assert status["history"]["outputs"][0]["why_not_current"] == "file modified"


def test_same_size_change_of_adopted_media_blocks(base: Path) -> None:
    _adopt(base, "vid_a", "aud_a")
    media = base / EP / "materials" / "vid_a" / "source_video.mp4"
    media.write_bytes(b"video-Z")
    status = _status(base)
    assert status["state"] == "blocked"
    assert status["current_version"]["media"]["video"]["state"] == "modified"
    with pytest.raises(SelectionError) as err:
        _render(base, "out_x")
    assert err.value.code == "media_changed"


def test_failed_and_cancelled_renders_are_quarantined_and_keep_the_last_success(base: Path) -> None:
    _adopt(base, "vid_a", "aud_a")
    _render(base, "out_ok")

    failed = _render(base, "out_fail", code=1)
    assert failed["bound"] is False and failed["state"] == "failed"
    assert "_interrupted/out_fail__failed__" in failed["quarantined"][0]

    # A cancelled (killed) render leaves only its in-progress marker behind.
    killed = base / EP / "renders" / "out_killed"
    killed.mkdir()
    (killed / ".render_in_progress.json").write_text("{}", encoding="utf-8")
    (killed / "rendered_video.mp4").write_bytes(b"partial")
    status = _status(base)
    assert status["current_output"]["output_id"] == "out_ok"
    assert "episodes/ep1/renders/out_killed" in status["interrupted"]
    assert status["unbound_outputs"] == []

    retry = _render(base, "out_retry")
    assert any("out_killed__interrupted__" in p for p in retry["earlier_quarantined"])
    assert _status(base)["current_output"]["output_id"] == "out_retry"


def test_render_that_finishes_after_the_adoption_changed_goes_to_history(base: Path) -> None:
    _adopt(base, "vid_a", "aud_a")
    _register(base, "vid_b", "source_video", b"video-B")
    _register(base, "aud_b", "source_audio", b"audio-B")
    result = render_selected_output(
        episode_dir=EP,
        base_dir=base,
        output_id="out_late",
        render_fn=_fake_render(base, during=lambda: _adopt(base, "vid_b", "aud_b")),
    )
    assert result["state"] == "history_late"
    status = _status(base)
    assert status["current_output"] is None
    assert status["history"]["outputs"][0]["output_id"] == "out_late"


def test_edit_change_moves_output_to_history(base: Path) -> None:
    _adopt(base, "vid_a", "aud_a")
    _render(base, "out_a")
    (base / EP / "edit_pack.json").write_text('{"cut_candidates": [1]}', encoding="utf-8")
    assert _status(base)["current_output"] is None


def test_tampered_selection_is_blocked_not_trusted(base: Path) -> None:
    _adopt(base, "vid_a", "aud_a")
    path = base / EP / "episode_selection.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["current_version"] = "sel_9999"
    path.write_text(json.dumps(doc), encoding="utf-8")
    status = _status(base)
    assert status["state"] == "blocked" and status["code"] == "tampered"


@pytest.mark.parametrize("link", [True, False])
def test_second_name_of_a_bound_output_is_not_unmatched(base: Path, link: bool) -> None:
    _adopt(base, "vid_a", "aud_a")
    _render(base, "out_a")
    video = base / EP / "renders" / "out_a" / "rendered_video.mp4"
    twin = video.with_name("final_video.mp4")
    twin.hardlink_to(video) if link else twin.write_bytes(video.read_bytes())
    assert _status(base)["unbound_outputs"] == []
    twin.unlink()
    twin.write_bytes(video.read_bytes()[::-1])
    assert _status(base)["unbound_outputs"] == ["episodes/ep1/renders/out_a/final_video.mp4"]


def test_legacy_outputs_are_unmatched_until_adopted(base: Path) -> None:
    legacy = base / EP / "renders" / "old"
    legacy.mkdir(parents=True)
    (legacy / "rendered_video.mp4").write_bytes(b"old")
    status = _status(base)
    assert status["unbound_outputs"] == ["episodes/ep1/renders/old/rendered_video.mp4"]
    stages = {s["id"]: s for s in build_episode_status(episode_dir=EP, base_dir=base)["pipeline"]["stages"]}
    assert stages["render"]["state"] == "manual_needed"
    assert "未照合" in stages["render"]["detail"]


def test_episode_pack_links_the_current_output_and_selection(base: Path) -> None:
    _adopt(base, "vid_a", "aud_a")
    _render(base, "out_a")
    pack = build_episode_pack(episode_dir=EP, base_dir=base)["pack"]
    assert pack["artifacts"]["render"]["output_id"] == "out_a"
    assert pack["artifacts"]["episode_selection"]["exists"] is True
    _register(base, "vid_b", "source_video", b"video-B")
    _register(base, "aud_b", "source_audio", b"audio-B")
    _adopt(base, "vid_b", "aud_b")
    changes = {c["slot"]: c["change"] for c in validate_episode_pack(pack_path=base / EP / "episode_pack.json", base_dir=base)["changes"]}
    assert changes["render"] == "disappeared"
    assert changes["episode_selection"] == "changed"


def test_wider_retake_preserves_edits_and_fails_closed(base: Path) -> None:
    import io
    import random
    import shutil
    import wave
    from src.cli.episode_selection import _align_retake
    from src.pipeline.episode_selection import build_use_timeline_status, revise_uses

    if not all(shutil.which(tool) for tool in ("ffmpeg", "ffprobe")):
        pytest.skip("audio alignment requires ffmpeg and ffprobe")
    ep = base / EP
    rng = random.Random(30)
    # Distinct onsets every 20 ms. The requested start differs from the measured one.
    frames = [rng.randbytes(320) if rng.random() > .5 else bytes(320) for _ in range(2100)]

    def pcm(samples):
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wav:
            wav.setparams((1, 2, 8000, 0, "NONE", ""))
            wav.writeframes(b"".join(samples))
        return buf.getvalue()

    def register_pair(name, samples, section, *, video_length=None):
        for prefix, kind, inputs in [
            ("v", "source_video", {"download_section": section}),
            ("a", "source_audio", {"local_path": f"{EP}/materials/v{name}/source_video.mp4"}),
        ]:
            mid = prefix + name
            data = pcm(samples[:video_length] if prefix == "v" else samples)
            _register(base, mid, kind, data)
            (ep / "materials" / mid / "fetch_receipt.json").write_text(json.dumps(
                {"material_id": mid, "sha256": _sha(data), "input": inputs}
            ), encoding="utf-8")

    register_pair("old", frames[500:2000], "*100-130")
    _adopt(base, "vold", "aold")
    (ep / "edit_pack.json").write_text(json.dumps({"subtitles": [
        {"id": "s", "start_seconds": 12, "end_seconds": 14, "text": "line"}
    ]}), encoding="utf-8")
    for op, start, end in [("set_range", 1, 29), ("cut_gap", 8, 11)]:
        revise_uses(episode_dir=EP, base_dir=base, edited_by="test",
                    edit={"op": op, "use_id": "use_001", "start": start, "end": end})
    saved = (ep / "episode_selection.json").read_bytes()
    for name, samples, code in [
        ("missing", None, "unknown_material"),
        ("short", frames, "insufficient_range"),
        ("drift", frames[:1200] + frames[1250:], "alignment_failed"),
        ("silent", [bytes(320)] * 2100, "alignment_failed"),
    ]:
        if samples:
            register_pair(name, samples, "*91-132", video_length=1900 if name == "short" else None)
        with pytest.raises(SelectionError) as exc:
            _adopt(base, "v" + name, "a" + name, align_retake=_align_retake)
        assert exc.value.code == code
        assert (ep / "episode_selection.json").read_bytes() == saved

    register_pair("new", frames, "*91-132")
    preview = _adopt(base, "vnew", "anew", align_retake=_align_retake, dry_run=True)
    assert (ep / "episode_selection.json").read_bytes() == saved
    version = _adopt(base, "vnew", "anew", align_retake=_align_retake)["version"]
    assert version["uses"] == preview["version"]["uses"]
    assert [u["source_range"] for u in version["uses"]] == [[11, 18], [21, 39]]
    assert version["excluded"][0]["source_range"] == [18, 21]
    assert version["subtitle_offset_seconds"] == 10
    seg = build_use_timeline_status(ep, base)["subtitles"]["segments"][0]
    assert (seg["source_start"], seg["output_start"]) == (22, 8)
    revise_uses(episode_dir=EP, base_dir=base, edited_by="test",
                edit={"op": "restore_gap", "gap_id": version["excluded"][0]["gap_id"]})
    assert build_use_timeline_status(ep, base)["subtitles"]["segments"][0]["output_start"] == 11
    reselect_version(episode_dir=EP, base_dir=base, selected_by="test", version_id=version["version_id"])
    assert build_use_timeline_status(ep, base)["subtitles"]["segments"] == [seg]
