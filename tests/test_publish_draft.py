"""PB-01: publish_draft の組み立て・検証・CLI。"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from src.cli import main as cli_main
from src.pipeline import publish_draft as pd
from src.pipeline.rights_manifest import set_compliance_status

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_RIGHTS = REPO_ROOT / "samples" / "episode_example" / "rights_manifest.json"


@pytest.fixture()
def episode(tmp_path: Path) -> Path:
    ep = tmp_path / "ep"
    ep.mkdir()
    rights = json.loads(SAMPLE_RIGHTS.read_text(encoding="utf-8"))
    rights["required_disclosures"] = [
        {"kind": "source_link", "text": "元動画: https://www.youtube.com/watch?v=XXXX"},
        {"kind": "rights_credit", "text": "© cover corp."},
    ]
    rights = set_compliance_status(rights, status="passed", checked_by="user:tester")
    (ep / "rights_manifest.json").write_text(json.dumps(rights, ensure_ascii=False), encoding="utf-8")
    (ep / "render").mkdir()
    (ep / "render" / "final.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x01" * 2048)
    (ep / "thumb.jpg").write_bytes(b"\xff\xd8\xff" + b"\x02" * 1024)
    return ep


def _build(ep: Path, **kw) -> dict:
    params = dict(
        episode_dir=ep,
        media_path=ep / "render" / "final.mp4",
        thumbnail_path=ep / "thumb.jpg",
        title="テスト切り抜き",
        description="本文",
        tags=["vtuber", "切り抜き"],
        made_for_kids=False,
        contains_synthetic_media=False,
    )
    params.update(kw)
    return pd.build_publish_draft(**params)


def test_build_binds_files_rights_and_appends_disclosures(episode: Path):
    draft = _build(episode)
    assert draft["media"]["path"] == "render/final.mp4"
    assert draft["media"]["sha256"] == pd.sha256_file(episode / "render" / "final.mp4")
    assert draft["thumbnail"]["mime"] == "image/jpeg"
    assert draft["status"]["privacyStatus"] == "private"
    assert draft["rights"]["binding_state"] == "current"
    assert "© cover corp." in draft["snippet"]["description"]
    assert draft["rights"]["disclosures_appended"] == [
        "元動画: https://www.youtube.com/watch?v=XXXX",
        "© cover corp.",
    ]
    issues = pd.validate_publish_draft(draft, draft_dir=episode)
    assert [i for i in issues if i.severity == "error"] == []


def test_disclosure_already_in_description_is_not_duplicated(episode: Path):
    draft = _build(episode, description="© cover corp. 本文")
    assert draft["snippet"]["description"].count("© cover corp.") == 1


def test_youtube_text_limits_are_errors(episode: Path):
    draft = _build(episode, title="x" * 101, description="<b>")
    codes = {i.code for i in pd.validate_publish_draft(draft, draft_dir=episode)}
    assert {"TEXT_TOO_LONG", "TEXT_FORBIDDEN_CHAR"} <= codes


def test_tags_total_counts_separators_and_quotes():
    assert pd.tags_total_chars(["ab", "c d"]) == 2 + (3 + 2) + 1
    draft_tags = ["t" * 99] * 6  # 594 + 5 > 500
    assert pd.tags_total_chars(draft_tags) > pd.TAGS_MAX_TOTAL_CHARS


def test_public_privacy_is_rejected_for_v1(episode: Path):
    draft = _build(episode)
    draft["status"]["privacyStatus"] = "public"
    codes = {i.code for i in pd.validate_publish_draft(draft, draft_dir=episode)}
    assert "PRIVACY_PUBLIC_NOT_SUPPORTED" in codes


def test_made_for_kids_must_be_explicit_bool(episode: Path):
    draft = _build(episode)
    del draft["status"]["selfDeclaredMadeForKids"]
    codes = {i.code for i in pd.validate_publish_draft(draft, draft_dir=episode)}
    assert "STATUS_BOOL_REQUIRED" in codes


def test_media_replaced_after_build_is_error(episode: Path):
    draft = _build(episode)
    (episode / "render" / "final.mp4").write_bytes(b"other")
    codes = {i.code for i in pd.validate_publish_draft(draft, draft_dir=episode)}
    assert {"FILE_SIZE_MISMATCH", "FILE_SHA256_MISMATCH"} <= codes


def test_rights_changed_after_build_is_error_but_values_are_not(episode: Path):
    draft = _build(episode)
    rights_path = episode / "rights_manifest.json"
    rights = json.loads(rights_path.read_text(encoding="utf-8"))
    rights["third_party_ip"] = [{"kind": "music", "name": "BGM", "rights_holder": "x", "permitted": False}]
    rights_path.write_text(json.dumps(rights, ensure_ascii=False), encoding="utf-8")
    issues = pd.validate_publish_draft(draft, draft_dir=episode)
    by_code = {i.code: i.severity for i in issues}
    assert by_code["RIGHTS_MANIFEST_CHANGED"] == "error"
    # permitted=false itself is not an error here (readback only)
    assert by_code["RIGHTS_BINDING_NOT_CURRENT"] == "warning"


def test_pending_rights_is_warning_not_error(episode: Path):
    rights_path = episode / "rights_manifest.json"
    rights = json.loads(rights_path.read_text(encoding="utf-8"))
    rights["compliance_check"] = {
        "status": "pending", "checked_at": None, "checked_by": None,
        "errors": [], "warnings": [], "review_version": "v1",
    }
    rights_path.write_text(json.dumps(rights, ensure_ascii=False), encoding="utf-8")
    draft = _build(episode)
    issues = pd.validate_publish_draft(draft, draft_dir=episode)
    assert not [i for i in issues if i.severity == "error"]
    assert any(i.code == "RIGHTS_BINDING_NOT_CURRENT" for i in issues)


def test_cli_build_and_validate_roundtrip(episode: Path, capsys):
    rc = cli_main.main([
        "build-publish-draft", "--episode-dir", str(episode),
        "--media", str(episode / "render" / "final.mp4"),
        "--thumbnail", str(episode / "thumb.jpg"),
        "--title", "t", "--tag", "a", "--tag", "b",
        "--made-for-kids", "no", "--synthetic-media", "no",
    ])
    assert rc == 0, capsys.readouterr()
    draft_path = episode / "publish_draft.json"
    assert draft_path.is_file()
    # refuses to overwrite
    assert cli_main.main([
        "build-publish-draft", "--episode-dir", str(episode),
        "--media", str(episode / "render" / "final.mp4"), "--title", "t",
        "--made-for-kids", "no", "--synthetic-media", "no",
    ]) == 1
    capsys.readouterr()
    assert cli_main.main(["validate-publish-draft", "--publish-draft", str(draft_path), "--format", "json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True and payload["privacy_status"] == "private"


def test_draft_moves_with_episode_dir(episode: Path, tmp_path: Path):
    draft = _build(episode)
    pd.save_publish_draft(draft, episode / "publish_draft.json")
    moved = tmp_path / "moved"
    shutil.copytree(episode, moved)
    loaded = pd.load_publish_draft(moved / "publish_draft.json")
    issues = pd.validate_publish_draft(loaded, draft_dir=moved)
    assert not [i for i in issues if i.severity == "error"]
