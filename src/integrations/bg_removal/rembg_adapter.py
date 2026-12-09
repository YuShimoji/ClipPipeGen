"""rembg CLI adapter (INT-04).

Runs `rembg i -m <model> <input> <output>` as a subprocess. The repo does not
depend on rembg; it is found via --rembg-path, CLIPPIPEGEN_REMBG, the default
tools venv, or PATH. Models with non-commercial licenses are refused here
(`bria-rmbg` is rembg's default and is CC BY-NC), so the model is always
passed explicitly. rembg downloads a model on first use, so only models whose
download was approved are runnable, and U2NET_HOME points at the tools
directory unless the operator set it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable

ENV_BINARY = "CLIPPIPEGEN_REMBG"
DEFAULT_MODEL = "isnet-anime"
# rembg model name -> license readback. Adding a model here also approves its
# automatic download by rembg, so it needs the same approval as any download.
ALLOWED_MODELS = {
    "isnet-anime": "Apache-2.0 (SkyTNT anime-segmentation; approved 2026-12-09)",
}
REFUSED_MODELS = {"bria-rmbg": "CC BY-NC 4.0 (non-commercial)"}
COMMAND_TIMEOUT_SECONDS = 600


class RembgError(Exception):
    """Raised when rembg cannot run or the model is not allowed."""


def default_tools_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    return Path(base) / "ClipPipeGen" / "tools" / "rembg"


def discover_rembg(explicit: str | Path | None = None) -> Path | None:
    if explicit:
        # an explicit path is never silently replaced by another install
        return Path(explicit) if Path(explicit).is_file() else None
    candidates: list[Path] = []
    env_value = os.environ.get(ENV_BINARY)
    if env_value:
        candidates.append(Path(env_value))
    venv = default_tools_dir() / "venv"
    candidates += [venv / "Scripts" / "rembg.exe", venv / "bin" / "rembg"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    found = shutil.which("rembg")
    return Path(found) if found else None


def check_model(model: str) -> str:
    if model in REFUSED_MODELS:
        raise RembgError(f"rembg model {model!r} is refused: {REFUSED_MODELS[model]}")
    if model not in ALLOWED_MODELS:
        allowed = ", ".join(sorted(ALLOWED_MODELS))
        raise RembgError(f"rembg model {model!r} is not in the allowed list ({allowed})")
    return ALLOWED_MODELS[model]


def model_home() -> Path:
    configured = os.environ.get("U2NET_HOME")
    return Path(configured) if configured else default_tools_dir() / "models"


def build_command(binary: Path, model: str, source: Path, output: Path) -> list[str]:
    return [str(binary), "i", "-m", model, str(source), str(output)]


def remove_background(
    *,
    source: Path,
    output: Path,
    model: str = DEFAULT_MODEL,
    rembg_path: str | Path | None = None,
    runner: Callable[..., subprocess.CompletedProcess] = subprocess.run,
    timeout_seconds: int = COMMAND_TIMEOUT_SECONDS,
) -> dict[str, object]:
    license_readback = check_model(model)
    if not source.is_file():
        raise RembgError(f"input image not found: {source}")
    binary = discover_rembg(rembg_path)
    if binary is None:
        where = str(rembg_path) if rembg_path else f"{ENV_BINARY}, {default_tools_dir() / 'venv'}, PATH"
        raise RembgError(f"rembg not found ({where}); install rembg[cpu,cli] or pass --rembg-path")
    output.parent.mkdir(parents=True, exist_ok=True)
    command = build_command(binary, model, source, output)
    env = dict(os.environ)
    env["U2NET_HOME"] = str(model_home())
    try:
        result = runner(
            command,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise RembgError(f"rembg timed out after {timeout_seconds} s") from exc
    except OSError as exc:
        raise RembgError(f"rembg could not start: {exc}") from exc
    if result.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
        output.unlink(missing_ok=True)
        lines = [line.strip() for line in (result.stderr or "").splitlines() if line.strip()]
        raise RembgError(
            f"rembg failed (exit {result.returncode}): {lines[-1][:300] if lines else 'no output image'}"
        )
    return {
        "tool": f"rembg:{model}",
        "rembg_path": str(binary).replace("\\", "/"),
        "model": model,
        "model_license": license_readback,
        "model_home": str(model_home()).replace("\\", "/"),
    }
