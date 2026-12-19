"""Pinned whisper.cpp assets: fetched once, kept only when the SHA-256 matches."""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path

import pytest

from src.integrations.stt import whisper_assets as wa


def _pin(monkeypatch, key: str, body: bytes) -> None:
    monkeypatch.setitem(wa.ASSETS, key, {**wa.ASSETS[key], "sha256": hashlib.sha256(body).hexdigest()})


def test_missing_models_are_fetched_once_and_checked(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(wa, "discover_whisper_cli", lambda *a: Path("whisper-cli"))
    bodies = {"model": b"m" * 10, "vad_model": b"v" * 10}
    for k, b in bodies.items():
        _pin(monkeypatch, k, b)
    calls = []

    def fetch(url: str, dest: Path) -> None:
        calls.append(url)
        dest.write_bytes(bodies["model"] if "turbo" in url else bodies["vad_model"])

    got = wa.ensure(model=None, vad_model=None, fetch=fetch)
    assert Path(got["model"]).read_bytes() == bodies["model"] and got["fetched"] == ["model", "vad_model"]
    wa.ensure(model=None, vad_model=None, fetch=fetch)
    assert len(calls) == 2  # second run reuses the verified files
    assert wa.ensure(model="mine.bin", vad_model="vad.bin", fetch=fetch)["fetched"] == []


def test_a_wrong_download_is_not_kept(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    with pytest.raises(wa.AssetError):
        wa.fetch_pinned("model", tmp_path / "m", fetch=lambda url, dest: dest.write_bytes(b"tampered"))
    assert list((tmp_path / "m").iterdir()) == []


def test_whisper_cli_is_unpacked_on_windows(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("Release/whisper-cli.exe", b"exe")
    _pin(monkeypatch, "whisper_cli_windows", buf.getvalue())
    monkeypatch.setattr(wa, "discover_whisper_cli", lambda *a: next(iter((tmp_path / "ClipPipeGen/tools/whisper.cpp").glob("*/whisper-cli.exe")), None))
    got = wa.ensure(model="m", vad_model="v", fetch=lambda url, dest: dest.write_bytes(buf.getvalue()), is_windows=True)
    assert got["fetched"] == ["whisper_cli"]
    assert (tmp_path / "ClipPipeGen/tools/whisper.cpp/install_receipt.json").is_file()
    monkeypatch.setattr(wa, "discover_whisper_cli", lambda *a: None)
    with pytest.raises(wa.AssetError):
        wa.ensure(model="m", vad_model="v", fetch=lambda url, dest: None, is_windows=False)
