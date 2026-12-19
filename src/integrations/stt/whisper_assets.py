"""Fetch the pinned whisper.cpp binary and models when they are missing.

make-episode calls this so a fresh machine does not stop for "where is the
model": each file comes from one fixed URL and is kept only if its SHA-256
matches the pin (the same pins as the README's tool table). Nothing else is
downloaded and nothing is replaced once present.
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

from .whisper_cpp_adapter import INSTALL_RECEIPT, default_tools_dir, discover_whisper_cli

ASSETS: dict[str, dict[str, str]] = {
    "model": {
        "url": "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin",
        "name": "ggml-large-v3-turbo-q5_0.bin",
        "sha256": "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2",
    },
    "vad_model": {
        "url": "https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v6.2.0.bin",
        "name": "ggml-silero-v6.2.0.bin",
        "sha256": "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987",
    },
    "whisper_cli_windows": {
        "url": "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip",
        "name": "whisper-bin-x64.zip",
        "sha256": "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b",
    },
}

Fetcher = Callable[[str, Path], None]


class AssetError(RuntimeError):
    pass


def models_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "ClipPipeGen" / "models"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path) -> None:
    with urllib.request.urlopen(url, timeout=60) as resp, dest.open("wb") as out:  # noqa: S310 (fixed https URLs)
        for chunk in iter(lambda: resp.read(1 << 20), b""):
            out.write(chunk)


def fetch_pinned(key: str, dest_dir: Path, *, fetch: Fetcher = _download) -> Path:
    asset = ASSETS[key]
    dest = dest_dir / asset["name"]
    if dest.is_file() and _sha256(dest) == asset["sha256"]:
        return dest
    dest_dir.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    fetch(asset["url"], part)
    got = _sha256(part)
    if got != asset["sha256"]:
        part.unlink(missing_ok=True)
        raise AssetError(f"{asset['name']}: SHA-256 {got} does not match the pin {asset['sha256']}")
    os.replace(part, dest)
    return dest


def ensure(*, model: str | None, vad_model: str | None, fetch: Fetcher = _download, is_windows: bool | None = None) -> dict[str, Any]:
    """Return model paths to use, fetching pinned ones for what was not given; also put whisper-cli in place on Windows."""
    done: dict[str, Any] = {"fetched": []}
    done["model"] = model or str(fetch_pinned("model", models_dir(), fetch=fetch))
    done["vad_model"] = vad_model or str(fetch_pinned("vad_model", models_dir(), fetch=fetch))
    if not model:
        done["fetched"].append("model")
    if not vad_model:
        done["fetched"].append("vad_model")
    windows = os.name == "nt" if is_windows is None else is_windows
    if discover_whisper_cli() is None:
        if not windows:
            raise AssetError("whisper-cli not found; on this OS build whisper.cpp or set CLIPPIPEGEN_WHISPER_CLI")
        tools = default_tools_dir()
        zpath = fetch_pinned("whisper_cli_windows", tools.parent / "_downloads", fetch=fetch)
        with zipfile.ZipFile(zpath) as z:
            z.extractall(tools)
        asset = ASSETS["whisper_cli_windows"]
        (tools / INSTALL_RECEIPT).write_text(json.dumps({"url": asset["url"], "sha256": asset["sha256"]}, indent=2), encoding="utf-8")
        done["fetched"].append("whisper_cli")
        if discover_whisper_cli() is None:
            raise AssetError(f"whisper-cli is not in {tools} after unpacking {asset['name']}")
    return done
