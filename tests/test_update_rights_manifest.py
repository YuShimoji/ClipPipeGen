"""CR-03: update-rights-manifest で skeleton から schema OK の manifest まで手編集なしで埋める。"""

from __future__ import annotations

import json
from pathlib import Path

from src.cli import main as cli_main
from src.cli.update_rights_manifest import source_video_from_info_json
from src.pipeline.rights_manifest import (
    evaluate_compliance_binding,
    validate_rights_manifest,
)

INFO = {
    "webpage_url": "https://www.youtube.com/watch?v=abc123",
    "extractor_key": "Youtube",
    "title": "配信タイトル",
    "channel": "Subaru Ch.",
    "channel_id": "UCvzGlP9oQwU--Y0r9id_jnA",
    "availability": "public",
    "live_status": "was_live",
    "duration": 7200,
    "upload_date": "20260718",
}


def _init(tmp_path: Path) -> Path:
    assert cli_main.main(["init-episode", "--episode-id", "ep_cr03", "--root", str(tmp_path)]) == 0
    return tmp_path / "ep_cr03" / "rights_manifest.json"


def test_info_json_mapping():
    sv = source_video_from_info_json(INFO)
    assert sv["url"].endswith("abc123") and sv["platform"] == "youtube"
    assert sv["vod_status"] == "public" and sv["membership_only"] is False
    assert sv["is_archived_live"] is True and sv["uploaded_at"] == "2026-07-18"
    assert source_video_from_info_json({"availability": "subscriber_only"})["vod_status"] == "members_only"


def test_fill_skeleton_to_schema_ok(tmp_path: Path, capsys):
    manifest = _init(tmp_path)
    info = tmp_path / "info.json"
    info.write_text(json.dumps(INFO, ensure_ascii=False), encoding="utf-8")
    rc = cli_main.main([
        "update-rights-manifest", "--rights-manifest", str(manifest),
        "--from-info-json", str(info),
        "--talent-name", "大空スバル", "--talent-agency", "hololive",
        "--talent-guideline-url", "https://hololivepro.com/terms/",
        "--talent-guideline-checked-at", "2026-12-09",
        "--add-third-party-ip", json.dumps({"kind": "game", "name": "G", "rights_holder": "P", "permitted": True}),
        "--add-disclosure", "source_link=元動画: https://www.youtube.com/watch?v=abc123",
    ])
    out = capsys.readouterr().out
    assert rc == 0 and "schema: OK" in out
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert validate_rights_manifest(data) == []
    assert data["talents"][0]["name"] == "大空スバル"
    assert data["required_disclosures"][0]["kind"] == "source_link"


def test_third_party_ip_needs_explicit_permitted(tmp_path: Path, capsys):
    manifest = _init(tmp_path)
    rc = cli_main.main([
        "update-rights-manifest", "--rights-manifest", str(manifest),
        "--add-third-party-ip", json.dumps({"kind": "music", "name": "BGM", "rights_holder": "x"}),
    ])
    assert rc == 1 and "permitted" in capsys.readouterr().err
    assert json.loads(manifest.read_text(encoding="utf-8"))["third_party_ip"] == []


def test_partial_talent_args_are_rejected_without_writing(tmp_path: Path, capsys):
    manifest = _init(tmp_path)
    before = manifest.read_text(encoding="utf-8")
    assert cli_main.main(["update-rights-manifest", "--rights-manifest", str(manifest), "--talent-name", "x"]) == 1
    assert manifest.read_text(encoding="utf-8") == before


def test_edit_after_passed_reports_stale_binding(tmp_path: Path, capsys):
    manifest = _init(tmp_path)
    assert cli_main.main(["set-compliance", "--rights-manifest", str(manifest), "--status", "passed", "--checked-by", "user:t"]) == 0
    capsys.readouterr()
    assert cli_main.main(["update-rights-manifest", "--rights-manifest", str(manifest), "--source-title", "new"]) == 0
    assert "re-run set-compliance" in capsys.readouterr().out
    assert evaluate_compliance_binding(json.loads(manifest.read_text(encoding="utf-8")))["state"] == "stale"
