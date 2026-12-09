"""INT-03 / INT-04: frame capture, background-removed PNG intake, rembg adapter."""

from __future__ import annotations

import json
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

from src.cli import extract_source_frame, receive_bg_removed_image, remove_background
from src.integrations.asset_fetch import ffmpeg_frame
from src.integrations.bg_removal import rembg_adapter
from src.pipeline.material_ledger import audit_ledger, compute_sha256, load_ledger, register_material, save_ledger, build_skeleton


@pytest.fixture(autouse=True)
def _isolate_installed_tools(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide real installs (LOCALAPPDATA tools dir, env overrides, PATH) so results do not depend on this machine."""

    import shutil

    from src.integrations.bg_removal import rembg_adapter as _rembg
    from src.integrations.stt import whisper_cpp_adapter as _wc

    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path_factory.mktemp("empty_localappdata")))
    monkeypatch.delenv(_wc.ENV_BINARY, raising=False)
    monkeypatch.delenv(_rembg.ENV_BINARY, raising=False)
    monkeypatch.delenv("U2NET_HOME", raising=False)
    hidden = set(_wc.BINARY_NAMES) | {"rembg", "rembg.exe"}
    real_which = shutil.which
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None if name in hidden else real_which(name, *a, **k))


def _png(path: Path, *, alpha: int | None) -> Path:
    """2x2 PNG. alpha=None -> RGB (no alpha channel); else RGBA with that alpha on half the pixels."""

    width = height = 2
    if alpha is None:
        color_type, pixel = 2, lambda i: bytes((200, 10, 10))
    else:
        color_type, pixel = 6, lambda i: bytes((200, 10, 10, alpha if i % 2 == 0 else 255))
    rows = b"".join(b"\x00" + b"".join(pixel(y * width + x) for x in range(width)) for y in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return path


def _episode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    episode = Path("episodes") / "ep_img"
    (episode / "materials" / "src_video").mkdir(parents=True)
    (episode / "rights_manifest.json").write_text(
        json.dumps({"episode_id": "ep_img", "compliance_check": {"status": "pending"}}), encoding="utf-8"
    )
    video = episode / "materials" / "src_video" / "source_video.mp4"
    video.write_bytes(b"not really a video")
    sidecar = {
        "schema_version": "v1",
        "asset_id": "src_video",
        "asset_path": video.as_posix(),
        "asset_hash_sha256": compute_sha256(video),
        "source": {
            "kind": "official_clip_permitted_source",
            "url": "https://www.youtube.com/watch?<query:redacted>",
            "retrieved_at": "2026-12-09T00:00:00Z",
            "retrieved_by": "tool:test",
            "retrieval_method": "asset_fetch_yt_dlp_video",
        },
        "license": {"kind": "unknown"},
        "usage_conditions": ["credit_required", "source_link_required"],
        "restrictions": {
            "thumbnail_use": "guideline_dependent",
            "commercial_use": "guideline_dependent",
            "modification": "allowed_minor_only",
            "redistribution": "denied",
        },
        "attribution_text": "出典: テスト配信",
    }
    sidecar_path = episode / "materials" / "src_video" / "sidecar.json"
    sidecar_path.write_text(json.dumps(sidecar, ensure_ascii=False), encoding="utf-8")
    ledger = register_material(
        build_skeleton("ep_img"),
        kind="source_video",
        subkind="source_video_original",
        file_path=video.as_posix(),
        sidecar_path=sidecar_path.as_posix(),
        intended_uses=["editing_video"],
        registered_by="tool:test",
        rights_manifest_id="ep_img",
        rights_status_at_registration="pending",
        material_id="src_video",
    )
    save_ledger(ledger, episode / "material_ledger.json")
    return episode


def _fake_ffmpeg(calls: list):
    def runner(args, **kwargs):
        calls.append(list(args))
        _png(Path(args[-1]), alpha=None)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    return runner


def _fake_rembg(calls: list, *, alpha: int = 0):
    def runner(args, **kwargs):
        calls.append((list(args), kwargs))
        _png(Path(args[-1]), alpha=alpha)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    return runner


def test_frame_then_rembg_chain_inherits_sidecar_and_audits(tmp_path, monkeypatch):
    episode = _episode(tmp_path, monkeypatch)
    ffmpeg_calls: list = []
    real_capture = ffmpeg_frame.capture_frame
    monkeypatch.setattr(
        extract_source_frame, "capture_frame", lambda **kw: real_capture(**kw, runner=_fake_ffmpeg(ffmpeg_calls))
    )
    assert extract_source_frame.run(
        ["--episode-id", "ep_img", "--video-material-id", "src_video", "--at", "12.5",
         "--material-id", "frame_001", "--ffmpeg-path", "fake-ffmpeg"]
    ) == 0
    assert ffmpeg_calls[0][ffmpeg_calls[0].index("-ss") + 1] == "12.500"

    rembg = tmp_path / "rembg.exe"
    rembg.write_bytes(b"fake")
    rembg_calls: list = []
    real_remove = rembg_adapter.remove_background
    monkeypatch.setattr(
        rembg_adapter, "remove_background", lambda **kw: real_remove(**kw, runner=_fake_rembg(rembg_calls))
    )
    assert remove_background.run(
        ["--episode-id", "ep_img", "--original-material-id", "frame_001", "--material-id", "char_001",
         "--rembg-path", str(rembg)]
    ) == 0
    args, kwargs = rembg_calls[0]
    assert args[1:4] == ["i", "-m", "isnet-anime"]
    assert kwargs["env"]["U2NET_HOME"].replace("\\", "/").endswith("ClipPipeGen/tools/rembg/models")

    ledger = load_ledger(episode / "material_ledger.json")
    by_id = {m["id"]: m for m in ledger["materials"]}
    assert by_id["frame_001"]["kind"] == "other" and by_id["frame_001"]["intended_uses"] == ["reference_only"]
    char = by_id["char_001"]
    assert (char["kind"], char["subkind"]) == ("character_image", "transparent_png")
    assert char["alpha_readback"]["transparent_pixel_count"] == 2
    sidecar = json.loads(Path(char["sidecar_path"]).read_text(encoding="utf-8"))
    assert sidecar["source"]["kind"] == "derived_from_other_asset"
    assert sidecar["derived_from"]["original_asset_id"] == "frame_001"
    assert sidecar["derived_from"]["tool"] == "rembg:isnet-anime"
    assert sidecar["restrictions"]["redistribution"] == "denied"
    assert sidecar["attribution_text"] == "出典: テスト配信"
    assert audit_ledger(ledger, base_dir=Path(".")) == []


def test_receive_manual_png_warns_on_fully_opaque_and_refuses_duplicates(tmp_path, monkeypatch, capsys):
    _episode(tmp_path, monkeypatch)
    opaque = _png(tmp_path / "in" / "cut.png", alpha=255)
    base = ["--episode-id", "ep_img", "--original-material-id", "src_video", "--material-id", "char_m",
            "--file", str(opaque), "--tool", "manual:photo-editor"]
    assert receive_bg_removed_image.run([*base, "--dry-run"]) == 0
    assert receive_bg_removed_image.run(base) == 0
    assert "opaque" in capsys.readouterr().err.lower()
    assert receive_bg_removed_image.run(base) == 1
    assert receive_bg_removed_image.run([*base, "--force"]) == 0
    no_alpha = _png(tmp_path / "in" / "rgb.png", alpha=None)
    assert receive_bg_removed_image.run(
        ["--episode-id", "ep_img", "--original-material-id", "src_video", "--material-id", "char_rgb",
         "--file", str(no_alpha)]
    ) == 1
    assert receive_bg_removed_image.run(
        ["--episode-id", "ep_img", "--original-material-id", "missing", "--material-id", "char_x",
         "--file", str(opaque)]
    ) == 1


def test_rembg_refuses_non_commercial_and_unapproved_models(tmp_path):
    with pytest.raises(rembg_adapter.RembgError, match="non-commercial"):
        rembg_adapter.check_model("bria-rmbg")
    with pytest.raises(rembg_adapter.RembgError, match="allowed list"):
        rembg_adapter.check_model("birefnet-general")
    src = _png(tmp_path / "a.png", alpha=None)
    with pytest.raises(rembg_adapter.RembgError, match="rembg not found"):
        rembg_adapter.remove_background(source=src, output=tmp_path / "o.png", rembg_path=tmp_path / "nope.exe")

    def failing(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="Traceback\nonnxruntime error: bad model\n")

    binary = tmp_path / "rembg.exe"
    binary.write_bytes(b"x")
    with pytest.raises(rembg_adapter.RembgError, match="bad model"):
        rembg_adapter.remove_background(source=src, output=tmp_path / "o.png", rembg_path=binary, runner=failing)
    assert not (tmp_path / "o.png").exists()


def test_frame_capture_failure_is_reported(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")

    def failing(args, **kwargs):
        return subprocess.CompletedProcess(args, 1, stdout="", stderr="v.mp4: Invalid data found when processing input\n")

    with pytest.raises(ffmpeg_frame.FrameCaptureError, match="Invalid data"):
        ffmpeg_frame.capture_frame(video=video, at_seconds=1.0, output=tmp_path / "f.png",
                                   ffmpeg_path="fake", runner=failing)
    with pytest.raises(ffmpeg_frame.FrameCaptureError, match=">= 0"):
        ffmpeg_frame.capture_frame(video=video, at_seconds=-1, output=tmp_path / "f.png", ffmpeg_path="fake")


def test_list_and_archive_materials(tmp_path, monkeypatch, capsys):
    from src.cli import list_materials, remove_material

    episode = _episode(tmp_path, monkeypatch)
    opaque = _png(tmp_path / "in" / "cut.png", alpha=0)
    assert receive_bg_removed_image.run(
        ["--episode-id", "ep_img", "--original-material-id", "src_video", "--material-id", "char_m",
         "--file", str(opaque)]
    ) == 0
    capsys.readouterr()
    assert list_materials.run(["--episode-id", "ep_img", "--kind", "character_image", "--format", "json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [m["id"] for m in listed["materials"]] == ["char_m"]
    assert listed["materials"][0]["derived_from"] == "src_video"

    assert remove_material.run(["--episode-id", "ep_img", "--material-id", "src_video", "--reason", "wrong clip"]) == 0
    assert "char_m is derived from src_video" in capsys.readouterr().err
    assert remove_material.run(["--episode-id", "ep_img", "--material-id", "src_video"]) == 1
    ledger = load_ledger(episode / "material_ledger.json")
    assert ledger["materials"][0]["archived"]["reason"] == "wrong clip"
    assert Path(ledger["materials"][0]["file_path"]).is_file()
    assert audit_ledger(ledger, base_dir=Path(".")) == []

    capsys.readouterr()
    assert list_materials.run(["--episode-id", "ep_img", "--format", "json"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [m["id"] for m in listed["materials"]] == ["char_m"] and listed["archived_hidden"] == 1
    assert remove_material.run(["--episode-id", "ep_img", "--material-id", "src_video", "--restore"]) == 0
    assert "archived" not in load_ledger(episode / "material_ledger.json")["materials"][0]
