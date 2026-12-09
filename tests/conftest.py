"""Regenerate the content_planning chain outputs from the tracked sample fixture.

Several tests read docs/content_planning/*.json as inputs. Those files are
build outputs of the CPD CLI chain, so they are not tracked; they are rebuilt
here from samples/content_planning/content_candidates_fixture.json.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
CPD_DIR = REPO_ROOT / "docs" / "content_planning"
CHAIN = (
    ("build-content-candidate-dashboard", "content_candidates.json"),
    ("build-episode-seed-drafts", "episode_seed_drafts.json"),
    ("resolve-episode-seed-sources", "episode_seed_source_resolution.json"),
    ("build-episode-init-plan", "episode_init_plan.json"),
    ("build-source-inspection-packet", "source_inspection_packet.json"),
    ("build-operator-cockpit", "operator_cockpit.json"),
    ("build-episode-workspace-plan", "episode_workspace_plan.json"),
)


# --- 試験用 subprocess の文字コードを環境に依存させない -------------------------
# Windows の既定（cp932）では、CLI 子プロセスが日本語を出力できず（UnicodeEncodeError）、
# 親も text=True で cp932 として読むため、`json.loads(None)` 型の失敗になる。
# 試験の subprocess は、子を UTF-8 で動かし、text モードの親も UTF-8 で読む。
_orig_popen_init = subprocess.Popen.__init__


def _utf8_popen_init(self, *args, **kwargs):
    env = kwargs.get("env")
    env = dict(os.environ if env is None else env)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    kwargs["env"] = env
    wants_text = kwargs.get("text") or kwargs.get("universal_newlines") or kwargs.get("encoding") or kwargs.get("errors")
    if wants_text and not kwargs.get("encoding"):
        kwargs["encoding"] = "utf-8"
        kwargs.setdefault("errors", "replace")
    _orig_popen_init(self, *args, **kwargs)


subprocess.Popen.__init__ = _utf8_popen_init


def pytest_sessionstart(session) -> None:
    for command, output in CHAIN:
        if (CPD_DIR / output).exists():
            continue
        subprocess.run(
            [sys.executable, "-m", "src.cli.main", command],
            cwd=REPO_ROOT,
            check=True,
            capture_output=True,
        )
