"""TH-02: thumbnail_export の検査・整形・readback。"""

from __future__ import annotations

import json
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

from src.integrations.render import thumbnail_export as te


def _png(path: Path, w: int, h: int, color_type: int = 2) -> Path:
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))

    ch = {2: 3, 6: 4}[color_type]
    raw = b"".join(b"\x00" + b"\x80" * (w * ch) for _ in range(h))
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, color_type, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    return path


def test_inspect_png_dimensions_and_alpha(tmp_path):
    info = te.inspect_image(_png(tmp_path / "a.png", 1280, 720, 6))
    assert (info["format"], info["width"], info["height"], info["has_alpha"]) == ("png", 1280, 720, True)


def test_requirements_flags(tmp_path):
    codes = lambda p: {f["code"]: f["severity"] for f in te.check_requirements(te.inspect_image(p))}
    assert codes(_png(tmp_path / "ok.png", 1280, 720)) == {}
    assert codes(_png(tmp_path / "small.png", 320, 180))["THUMB_WIDTH_TOO_SMALL"] == "error"
    assert codes(_png(tmp_path / "sq.png", 800, 800))["THUMB_ASPECT_NOT_16_9"] == "error"
    assert codes(_png(tmp_path / "hd.png", 1920, 1080))["THUMB_NOT_RECOMMENDED_SIZE"] == "warn"
    bad = tmp_path / "x.bin"
    bad.write_bytes(b"not an image")
    assert codes(bad)["THUMB_FORMAT_UNSUPPORTED"] == "error"


def test_exact_size_copied_as_is_and_extension_mismatch_reencodes(tmp_path):
    src = _png(tmp_path / "s.png", 1280, 720)
    calls = []

    def runner(cmd, **kw):
        calls.append(cmd)
        Path(cmd[-1]).write_bytes(b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x02\x00\x00\x01\x00\x01\x00\x00" + b"\xff\xc0\x00\x0b\x08\x02\xd0\x05\x00\x01\x01\x11\x00")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    r = te.finalize_thumbnail(src, tmp_path / "o.png", ffmpeg_path="ffmpeg", runner=runner)
    assert r["action"] == "copied_as_is" and not calls and not r["errors"]
    r = te.finalize_thumbnail(src, tmp_path / "o.jpg", ffmpeg_path="ffmpeg", runner=runner)
    assert r["action"] == "reencoded_jpeg_1280x720" and calls
    assert (r["output_image"]["width"], r["output_image"]["height"]) == (1280, 720)


def test_jpeg_quality_steps_down_until_under_2mb(tmp_path):
    src = _png(tmp_path / "s.png", 1920, 1080)
    sizes = iter([te.MAX_BYTES + 1, te.MAX_BYTES - 1])
    qs = []

    def runner(cmd, **kw):
        qs.append(cmd[cmd.index("-q:v") + 1])
        Path(cmd[-1]).write_bytes(b"\xff\xd8" + b"\xff\xc0\x00\x0b\x08\x02\xd0\x05\x00\x01\x01\x11\x00" + b"0" * (next(sizes) - 15))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    r = te.finalize_thumbnail(src, tmp_path / "o.jpg", ffmpeg_path="ffmpeg", runner=runner)
    assert qs == ["2", "4"] and not r["errors"]


def test_errors_missing_source_ffmpeg_and_unsupported(tmp_path, monkeypatch):
    assert te.finalize_thumbnail(tmp_path / "none.png", tmp_path / "o.png")["errors"] == ["SOURCE_IMAGE_NOT_FOUND"]
    monkeypatch.setattr(te.shutil, "which", lambda _n: None)
    r = te.finalize_thumbnail(_png(tmp_path / "s.png", 1920, 1080), tmp_path / "o.jpg")
    assert r["errors"] == ["FFMPEG_NOT_FOUND"]


def test_patch_result_readback_binds_ymmp_sha(tmp_path):
    ymmp = tmp_path / "t.ymmp"
    ymmp.write_text("{}", encoding="utf-8")
    pr = tmp_path / "pr.json"
    pr.write_text(json.dumps({"patch_result": {"output_ymmp_path": str(ymmp), "applied_slots": [{"slot_id": "thumb.text.title"}]}}), encoding="utf-8")
    r = te.finalize_thumbnail(_png(tmp_path / "s.png", 1280, 720), tmp_path / "o.png", patch_result_path=pr)
    d = r["derived_from_patch_result"]
    assert d["output_ymmp_sha256"] == te.sha256_file(ymmp) and d["applied_slots"] == ["thumb.text.title"]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_real_ffmpeg_reencode_1080p_to_720p_jpeg(tmp_path):
    r = te.finalize_thumbnail(_png(tmp_path / "s.png", 1920, 1080), tmp_path / "o.jpg")
    assert not r["errors"], r
    o = r["output_image"]
    assert (o["format"], o["width"], o["height"]) == ("jpeg", 1280, 720) and o["size_bytes"] < te.MAX_BYTES
