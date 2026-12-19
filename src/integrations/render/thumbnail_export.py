"""TH-02: YMM4 から書き出したサムネ画像を YouTube 要件へ整え、readback を残す。

YMM4 は外部ツールで Python から操作しない。担当が YMM4 を画面操作で開いて書き出した静止画
（PNG/JPEG）を受け取り、要件検査 → 必要なら ffmpeg で 1280x720 へ整形 →
thumbnail_export.json に sha256 / 寸法 / 容量 / 元 .ymmp の sha256 を残す。

YouTube 要件（support.google.com/youtube/answer/72431）:
  推奨 1280x720（幅 640 以上）、16:9、2MB 未満、JPG / GIF / PNG。
"""

from __future__ import annotations

import hashlib
import shutil
import struct
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

SCHEMA_VERSION = "v1"
TARGET_WIDTH = 1280
TARGET_HEIGHT = 720
MIN_WIDTH = 640
MAX_BYTES = 2 * 1024 * 1024
ALLOWED_FORMATS = {"png", "jpeg", "gif"}
JPEG_QUALITY_STEPS = (2, 4, 6, 9, 13, 18, 24)  # ffmpeg -q:v（小さいほど高画質）

Runner = Callable[..., Any]


class ThumbnailExportError(Exception):
    pass


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def inspect_image(path: str | Path) -> dict[str, Any]:
    """マジックバイトから形式・寸法・alpha 有無を読む（stdlib のみ）。"""
    p = Path(path)
    data = p.read_bytes()
    info: dict[str, Any] = {
        "path": str(p),
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "format": None,
        "width": None,
        "height": None,
        "has_alpha": False,
    }
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 26:
        info["format"] = "png"
        info["width"], info["height"] = struct.unpack(">II", data[16:24])
        info["has_alpha"] = data[25] in (4, 6)
    elif data[:6] in (b"GIF87a", b"GIF89a"):
        info["format"] = "gif"
        info["width"], info["height"] = struct.unpack("<HH", data[6:10])
    elif data[:2] == b"\xff\xd8":
        info["format"] = "jpeg"
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg_len = struct.unpack(">H", data[i + 2 : i + 4])[0]
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                info["height"], info["width"] = struct.unpack(">HH", data[i + 5 : i + 9])
                break
            i += 2 + seg_len
    return info


def check_requirements(info: dict[str, Any]) -> list[dict[str, str]]:
    """YouTube 要件の検査。severity=error は upload に渡せない、warn は readback のみ。"""
    findings: list[dict[str, str]] = []

    def add(code: str, severity: str, message: str) -> None:
        findings.append({"code": code, "severity": severity, "message": message})

    if info.get("format") not in ALLOWED_FORMATS:
        add("THUMB_FORMAT_UNSUPPORTED", "error", "PNG / JPEG / GIF のいずれでもない（または読めない）")
        return findings
    w, h = info.get("width"), info.get("height")
    if not w or not h:
        add("THUMB_DIMENSIONS_UNREADABLE", "error", "寸法を読めない")
        return findings
    if w < MIN_WIDTH:
        add("THUMB_WIDTH_TOO_SMALL", "error", f"幅 {w}px < 最小 {MIN_WIDTH}px")
    if abs(w * 9 - h * 16) > max(w, 16):  # 16:9 から約 1 ピクセル行以上ずれる
        add("THUMB_ASPECT_NOT_16_9", "error", f"{w}x{h} は 16:9 ではない")
    elif (w, h) != (TARGET_WIDTH, TARGET_HEIGHT):
        add("THUMB_NOT_RECOMMENDED_SIZE", "warn", f"{w}x{h}（推奨は {TARGET_WIDTH}x{TARGET_HEIGHT}）")
    if info["size_bytes"] >= MAX_BYTES:
        add("THUMB_FILE_TOO_LARGE", "error", f"{info['size_bytes']} bytes >= {MAX_BYTES}（2MB 未満が必要）")
    if info.get("has_alpha"):
        add("THUMB_HAS_ALPHA", "warn", "透過あり。YouTube 側の背景合成に依存する")
    return findings


def _has_error(findings: list[dict[str, str]]) -> bool:
    return any(f["severity"] == "error" for f in findings)


def _ffmpeg_convert(
    ffmpeg: str, src: Path, dst: Path, *, q: int | None, runner: Runner
) -> None:
    vf = (
        f"scale={TARGET_WIDTH}:{TARGET_HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={TARGET_WIDTH}:{TARGET_HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=black,format=yuvj420p"
        if q is not None
        else (
            f"scale={TARGET_WIDTH}:{TARGET_HEIGHT}:force_original_aspect_ratio=decrease,"
            f"pad={TARGET_WIDTH}:{TARGET_HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=black"
        )
    )
    cmd = [ffmpeg, "-y", "-v", "error", "-i", str(src), "-vf", vf, "-frames:v", "1"]
    if q is not None:
        cmd += ["-q:v", str(q)]
    cmd.append(str(dst))
    proc = runner(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise ThumbnailExportError(f"ffmpeg failed: {(proc.stderr or '')[-300:]}")


def finalize_thumbnail(
    source_image: str | Path,
    output_path: str | Path,
    *,
    patch_result_path: str | Path | None = None,
    ffmpeg_path: str | None = None,
    runner: Runner = subprocess.run,
) -> dict[str, Any]:
    """画像を検査し、要件を満たさなければ 1280x720 へ整形して出力。readback dict を返す。"""
    src = Path(source_image)
    out = Path(output_path)
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "source_image": None,
        "output_image": None,
        "action": None,
        "findings": [],
        "derived_from_patch_result": None,
        "errors": [],
    }
    if not src.is_file():
        result["errors"].append("SOURCE_IMAGE_NOT_FOUND")
        return result

    src_info = inspect_image(src)
    result["source_image"] = src_info
    src_findings = check_requirements(src_info)

    if patch_result_path:
        pr = Path(patch_result_path)
        if pr.is_file():
            import json

            data = json.loads(pr.read_text(encoding="utf-8"))
            ymmp = (data.get("patch_result") or {}).get("output_ymmp_path")
            ymmp_p = Path(ymmp) if ymmp else None
            result["derived_from_patch_result"] = {
                "patch_result_path": str(pr),
                "output_ymmp_path": ymmp,
                "output_ymmp_sha256": sha256_file(ymmp_p) if ymmp_p and ymmp_p.is_file() else None,
                "applied_slots": [s.get("slot_id") for s in (data.get("patch_result") or {}).get("applied_slots", [])],
            }
        else:
            result["errors"].append("PATCH_RESULT_NOT_FOUND")

    out.parent.mkdir(parents=True, exist_ok=True)

    ext_ok = {"png": {".png"}, "jpeg": {".jpg", ".jpeg"}, "gif": {".gif"}}.get(src_info["format"], set())
    as_is = (
        not _has_error(src_findings)
        and (src_info["width"], src_info["height"]) == (TARGET_WIDTH, TARGET_HEIGHT)
        and out.suffix.lower() in ext_ok  # 拡張子と中身の形式を食い違わせない
    )
    if as_is:
        if src.resolve() != out.resolve():
            shutil.copyfile(src, out)
        result["action"] = "copied_as_is"
    else:
        ffmpeg = ffmpeg_path or shutil.which("ffmpeg")
        if not ffmpeg:
            result["errors"].append("FFMPEG_NOT_FOUND")
            result["findings"] = src_findings
            return result
        if src_info["format"] not in ALLOWED_FORMATS:
            result["errors"].append("SOURCE_FORMAT_UNSUPPORTED")
            result["findings"] = src_findings
            return result
        try:
            # まず無劣化の PNG、2MB を超えたら JPEG の画質を段階的に下げる
            if out.suffix.lower() not in (".png", ".jpg", ".jpeg"):
                raise ThumbnailExportError("output must end with .png / .jpg / .jpeg")
            if out.suffix.lower() == ".png":
                _ffmpeg_convert(ffmpeg, src, out, q=None, runner=runner)
                action = "reencoded_png_1280x720"
            else:
                action = "reencoded_jpeg_1280x720"
                for q in JPEG_QUALITY_STEPS:
                    _ffmpeg_convert(ffmpeg, src, out, q=q, runner=runner)
                    if out.stat().st_size < MAX_BYTES:
                        break
        except ThumbnailExportError as exc:
            result["errors"].append("FFMPEG_FAILED")
            result["ffmpeg_error"] = str(exc)
            return result
        result["action"] = action

    out_info = inspect_image(out)
    result["output_image"] = out_info
    out_findings = check_requirements(out_info)
    result["findings"] = out_findings
    if _has_error(out_findings):
        result["errors"].append("OUTPUT_FAILS_YOUTUBE_REQUIREMENTS")
    return result
