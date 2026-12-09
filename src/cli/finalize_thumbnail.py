"""finalize-thumbnail subcommand: TH-02 YMM4 書き出し画像を YouTube 要件へ整える。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.integrations.render.thumbnail_export import finalize_thumbnail


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="finalize-thumbnail",
        description=(
            "Validate a YMM4-exported still image against YouTube thumbnail "
            "requirements (1280x720 recommended, 16:9, <2MB, PNG/JPEG/GIF), "
            "re-encode via ffmpeg when needed, and write thumbnail_export.json."
        ),
    )
    parser.add_argument("--image", required=True, help="YMM4 で書き出した静止画")
    parser.add_argument("--output", required=True, help="整形後の出力画像 (.jpg / .png)")
    parser.add_argument("--output-result", required=True, help="thumbnail_export.json の出力先")
    parser.add_argument("--patch-result", help="thumbnail_patch_result.json（元 .ymmp との対応を readback）")
    parser.add_argument("--ffmpeg", help="ffmpeg 実行ファイルのパス（既定: PATH）")
    args = parser.parse_args(argv)

    result = finalize_thumbnail(
        args.image,
        args.output,
        patch_result_path=args.patch_result,
        ffmpeg_path=args.ffmpeg,
    )
    out = Path(args.output_result)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if result["errors"]:
        print(f"finalize-thumbnail FAILED: {result['errors']}", file=sys.stderr)
        return 1
    o = result["output_image"]
    print(f"finalize-thumbnail OK ({result['action']}) -> {args.output} {o['width']}x{o['height']} {o['size_bytes']}B")
    return 0
