"""SH-12 characterization: pin the encode commands and filter graphs of the
five builders whose encode/validation parts move to the shared render core.

Digests were taken before the refactor. On mismatch the assertion shows the
current payload so the exact changed token is visible.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.integrations.render import common_context_probe as s1
from src.integrations.render import editorial_video_candidate as out13
from src.integrations.render import evidence_linked_comparison as s2
from src.integrations.render import persona_led_stream_digest as digest
from src.integrations.render import real_video_pipeline as out12

GOLDEN = {
    "out12": "e394815d23e730d4c02ba33ea1967cc5e5b059239036275c02b8f96aa9c5e008",
    "out13": "3c02fcd7fc5f0d98d758aaf1cb67c762a0bfcb8e8a8fe1ec63409ce3999c4110",
    "s1": "13cbafef8d8593ed7750194c1e7d3a9346a16fa2832173fd1eec2f3465ce9e25",
    "s2": "e1d73c631007c162b6c5359b3dddf962b4d57aad55e42efeed1d97ccd54556b0",
    "digest": "f50c20b4038bb697cd37404bda4eeda2dd2e82ed491399c4dd2c7dbf83eab7b4",
}

CUTS = [
    {"cut_id": "c1", "source_in_seconds": 1.5, "source_out_seconds": 4.25},
    {"cut_id": "c2", "source_in_seconds": 10.0, "source_out_seconds": 12.333333},
]


def _sha(payload: object) -> str:
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def _relative(command: list[str], tmp_path: Path) -> list[str]:
    base = str(tmp_path)
    return [part.replace(base, "<tmp>").replace("\\", "/") for part in command]


class _Recorder:
    def __init__(self, fail_first: bool = False) -> None:
        self.commands: list[list[str]] = []
        self.filters: list[str] = []
        self.fail_first = fail_first

    def __call__(self, command, **kwargs):
        command = [str(part) for part in command]
        self.commands.append(command)
        if "-filter_complex_script" in command:
            script = Path(command[command.index("-filter_complex_script") + 1])
            if script.is_file():
                self.filters.append(script.read_text(encoding="utf-8"))
        if self.fail_first and len(self.commands) == 1:
            return SimpleNamespace(returncode=1, stdout="", stderr="encoder missing")
        Path(command[-1]).write_bytes(b"mp4")
        return SimpleNamespace(returncode=0, stdout="", stderr="")


def _check(name: str, payload: dict) -> None:
    assert _sha(payload) == GOLDEN[name], json.dumps(payload, ensure_ascii=False, indent=1)


def test_out12_render_timeline_is_unchanged(tmp_path: Path) -> None:
    recorder = _Recorder(fail_first=True)
    result = out12.render_timeline(
        source_path=Path("SRC.mp4"),
        video_path=tmp_path / "final_video.mp4",
        cuts=CUTS,
        ffmpeg_path="ffmpeg",
        runner=recorder,
    )
    _check(
        "out12",
        {
            "commands": [_relative(c, tmp_path) for c in recorder.commands],
            "filters": recorder.filters,
            "result": result,
            "filter_text": out12.render_filter_complex(CUTS),
        },
    )


def test_out13_render_editorial_timeline_is_unchanged(tmp_path: Path) -> None:
    font = tmp_path / "fonts" / "keifont.ttf"
    font.parent.mkdir()
    font.write_bytes(b"font")
    recorder = _Recorder()
    result = out13.render_editorial_timeline(
        source_path=Path("SRC.mp4"),
        video_path=tmp_path / "final_video.mp4",
        cuts=CUTS,
        ass_path=tmp_path / "editorial_subtitles.ass",
        font_file=font,
        ffmpeg_path="ffmpeg",
        runner=recorder,
    )
    no_font = out13.render_editorial_filter_complex(
        cuts=CUTS, ass_path=tmp_path / "x.ass", font_file=tmp_path / "missing.ttf"
    )
    _check(
        "out13",
        {
            "commands": [_relative(c, tmp_path) for c in recorder.commands],
            "filters": [f.replace(tmp_path.resolve().as_posix().replace(":", "\\:"), "<tmp>") for f in recorder.filters],
            "result": result,
            "no_font_filter": no_font.replace(tmp_path.resolve().as_posix().replace(":", "\\:"), "<tmp>"),
        },
    )


def test_s1_common_context_render_is_unchanged(tmp_path: Path) -> None:
    cuts = [
        {"source_id": "a", "source_in": 1.0, "source_out": 3.5},
        {"source_id": "b", "source_in": 7.25, "source_out": 9.0},
    ]
    filter_text = s1.render_filter_complex(
        cuts=cuts, source_input_indexes={"a": 0, "b": 1}, ass_path=tmp_path / "o.ass"
    )
    recorder = _Recorder()
    s1.render_video(
        final_video=tmp_path / "final_video.mp4",
        sources=[{"media_path": Path("A.mp4")}, {"media_path": Path("B.mp4")}],
        filter_path=tmp_path / "filter.txt",
        ffmpeg_path="ffmpeg",
        runner=recorder,
    )
    _check(
        "s1",
        {
            "commands": [_relative(c, tmp_path) for c in recorder.commands],
            "filter_text": filter_text.replace(tmp_path.resolve().as_posix().replace(":", "\\:"), "<tmp>"),
        },
    )


@pytest.mark.parametrize("name, module", [("s2", s2), ("digest", digest)])
def test_two_source_render_video_is_unchanged(name, module, tmp_path: Path, monkeypatch) -> None:
    seen: list[list[str]] = []

    def fake_run(command, *, stage):
        seen.append([str(part) for part in command])
        Path(command[-1]).write_bytes(b"mp4")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(module, "_run", fake_run)
    module.render_video(
        final_video=tmp_path / "final_video.mp4",
        filter_path=tmp_path / "filter.txt",
        source_bindings=[
            {"locators": {"media": {"path": "A.mp4"}}},
            {"locators": {"media": {"path": "B.mp4"}}},
        ],
        ffmpeg_path="ffmpeg",
    )
    _check(name, {"commands": [_relative(c, tmp_path) for c in seen]})
