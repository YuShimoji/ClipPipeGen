"""trace-clip-source: clip description -> original stream link, timestamp and section."""

from __future__ import annotations

import json
from pathlib import Path

from src.cli import trace_clip_source as tc

DESC = """銃ししろんの強さに驚くスバルおかゆ
元配信
スバル: https://www.youtube.com/live/AAAAAAAAAAA?si=x&t=5541
おかゆ: https://youtu.be/BBBBBBBBBBB?t=1h32m40s
ぼたん https://www.youtube.com/watch?v=CCCCCCCCCCC
この動画 https://youtu.be/CLIPCLIPCLI
"""


def test_candidates_put_timestamped_links_first_and_skip_the_clip_itself() -> None:
    found = tc.candidates({"id": "CLIPCLIPCLI", "description": DESC})
    assert [c["video_id"] for c in found] == ["AAAAAAAAAAA", "BBBBBBBBBBB", "CCCCCCCCCCC"]
    assert found[0]["times"] == [5541.0] and found[1]["times"] == [5560.0] and found[2]["times"] == []
    assert "スバル" in found[0]["context"]


def test_section_pads_before_the_moment_and_covers_the_clip() -> None:
    assert tc.propose_section(5541, 95) == "1:31:21-1:34:56"
    assert tc.propose_section(30, None) == "0:00:00-0:03:30"
    assert tc.propose_section(100, 2000) == "0:00:40-0:11:40"  # capped at 10 minutes after the moment


def test_cli_reads_saved_metadata(tmp_path: Path, capsys) -> None:
    info = tmp_path / "clip.json"
    info.write_text(json.dumps({"id": "CLIPCLIPCLI", "title": "t", "duration": 95, "description": DESC}, ensure_ascii=False), encoding="utf-8")
    assert tc.run(["--info-json", str(info)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["candidates"][0]["sections"] == ["1:31:21-1:34:56"]


def test_no_link_is_reported_not_guessed(tmp_path: Path, capsys) -> None:
    info = tmp_path / "clip.json"
    info.write_text(json.dumps({"id": "X" * 11, "description": "no links here"}), encoding="utf-8")
    assert tc.run(["--info-json", str(info)]) == 1
    assert "note" in json.loads(capsys.readouterr().out)


# ---------- deciding without asking ----------

import pytest
import shutil as _shutil
import subprocess as _subprocess

from src.integrations.asset_fetch import locate_clip


def _bursty_wav(path: Path, seconds: int, seed: int) -> None:
    import array
    import random
    import wave

    rnd = random.Random(seed)
    rate, amp, buf = 8000, 0, array.array("h")
    for _ in range(seconds * 10):
        if rnd.random() < 0.15:
            amp = rnd.choice([0, 2000, 6000, 12000])
        buf.extend(int(rnd.gauss(0, 1) * amp * 0.3) for _ in range(rate // 10))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(buf.tobytes())


needs_ffmpeg = pytest.mark.skipif(not _shutil.which("ffmpeg"), reason="needs FFmpeg")


@needs_ffmpeg
def test_clip_without_time_is_found_in_the_stream_by_its_audio(tmp_path: Path, capsys) -> None:
    _bursty_wav(tmp_path / "stream.wav", 900, 3)
    _subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "512.4", "-t", "120", "-i", str(tmp_path / "stream.wav"), "-f", "lavfi", "-t", "120",
                     "-i", "sine=frequency=330", "-filter_complex", "[1]volume=0.15[m];[0][m]amix=inputs=2", str(tmp_path / "clip.m4a")], check=True)
    info = tmp_path / "clip.json"
    info.write_text(json.dumps({"id": "C" * 11, "duration": 120, "description": "元配信 https://www.youtube.com/watch?v=" + "S" * 11}), encoding="utf-8")
    assert tc.run(["--info-json", str(info), "--decide", "--clip-audio", str(tmp_path / "clip.m4a"), "--source-audio", str(tmp_path / "stream.wav"),
                   "--cache-dir", str(tmp_path / "cache")]) == 0
    decision = json.loads(capsys.readouterr().out)["decision"]
    assert decision["method"] == "audio_match" and decision["source_url"].endswith("S" * 11)
    start, end = decision["section"].split("-")
    assert tc.parse_hms(start) == pytest.approx(452, abs=2) and tc.parse_hms(end) == pytest.approx(692, abs=2)
    assert (tmp_path / "cache" / ("C" * 11) / "decision.json").is_file()


def test_no_match_falls_back_to_most_replayed_then_the_clip(tmp_path: Path) -> None:
    info = {"id": "C" * 11, "duration": 200, "webpage_url": "https://www.youtube.com/watch?v=" + "C" * 11}
    found = [{"video_id": "S" * 11, "url": "https://www.youtube.com/watch?v=" + "S" * 11, "times": [], "order": 0}]
    no_match = lambda a, b: {"windows": [{"clip_start": 0, "stream_start": 10, "length": 30, "z": 3.0, "margin": 1.0, "found": False}], "found": False}  # noqa: E731
    kw = dict(prefer=None, before=60, after=60, cap=600, clip_audio=lambda: Path("c"), source_audio=lambda v: Path("s"), locate=no_match)
    d = tc.decide(info, found, source_info=lambda v: {"heatmap": [{"start_time": 100, "value": 0.2}, {"start_time": 5000, "value": 1.0}]}, **kw)
    assert d["method"] == "most_replayed" and d["section"].startswith("1:22:20")
    d = tc.decide(info, found, source_info=lambda v: {}, **kw)
    assert d["method"] == "clip_itself" and d["source_url"].endswith("C" * 11) and d["section"] is None
    assert [t["rule"] for t in d["tried"]] == ["audio_match", "most_replayed"]


def test_a_stream_the_person_picked_is_used_even_if_not_linked(tmp_path: Path) -> None:
    info = {"id": "C" * 11, "duration": 100}
    seen = []
    d = tc.decide(info, [], prefer="https://www.youtube.com/watch?v=" + "P" * 11, before=60, after=60, cap=600, clip_audio=lambda: Path("c"),
                  source_audio=lambda v: seen.append(v) or Path("s"), source_info=lambda v: {}, locate=lambda a, b: {"windows": [], "found": False})
    assert seen == ["P" * 11] and d["method"] == "clip_itself"


def test_windows_from_far_apart_places_keep_the_largest_group() -> None:
    match = {"windows": [{"stream_start": s, "length": 30, "found": True} for s in (100, 130, 160, 9000)]}
    assert tc.section_from_match(match, before=60, after=60, cap=600) == "0:00:40-0:04:10"
    assert locate_clip.MIN_Z > 0


# ---------- caption matching (no media download) ----------

from src.integrations.asset_fetch import locate_clip_text


def _json3(lines: list[tuple[float, str]]) -> dict:
    return {"events": [{"tStartMs": int(t * 1000), "segs": [{"utf8": s}]} for t, s in lines]}


_TALK = [
    "ガソリン奴隷です よろしくお願いします", "渡辺の正面でえいえいってやってたら急にバーンって死ぬ", "手厚いサポート助かる",
    "紫つぶつぶがオイルシェールだ", "一日外出券って言われてる", "ペリカで草 班長かよ", "銃ししろん強すぎる間近で見ると",
    "フレンドリーファイヤを防ぐにはどうしたらいい", "おかゆの家に帰ってきた感じするわ", "ヘビめっちゃいるポルカへのお土産",
]


def test_captions_place_clip_windows_in_the_stream() -> None:
    filler = [f"雑談{i}番目のなにか{i * 7 % 13}の話{i % 5}" for i in range(400)]
    stream = [(i * 5.0, filler[i]) for i in range(400)]
    stream[200:210] = [(1000.0 + k * 5.0, _TALK[k]) for k in range(10)]  # the moment at 1000 s
    clip = [(k * 5.0, _TALK[k]) for k in range(10)]
    match = locate_clip_text.locate(locate_clip_text.chars(_json3(clip)), locate_clip_text.chars(_json3(stream)))
    assert match["found"]
    assert all(990 <= w["stream_start"] <= 1050 for w in match["windows"] if w["found"])
    scenes = locate_clip_text.scenes(match)
    assert scenes and scenes[0]["clip_start"] == 0.0


def test_decide_prefers_captions_over_audio_and_picks_the_better_stream(tmp_path: Path) -> None:
    info = {"id": "CLIPCLIPCLI", "duration": 50, "description": "https://youtu.be/AAAAAAAAAAA https://youtu.be/BBBBBBBBBBB"}
    found = tc.candidates(info)
    weak = {"windows": [{"clip_start": 0.0, "stream_start": 100.0, "length": 20.0, "score": 12.0, "second": 1.0, "found": True}], "found": True, "found_share": 0.5}
    strong = {"windows": [{"clip_start": 0.0, "stream_start": 900.0, "length": 20.0, "score": 40.0, "second": 1.0, "found": True},
                          {"clip_start": 20.0, "stream_start": 920.0, "length": 20.0, "score": 30.0, "second": 1.0, "found": True}],
              "found": True, "found_share": 1.0}

    def no_audio(*_a):
        raise AssertionError("audio must not be fetched when captions decide")

    decision = tc.decide(info, found, prefer=None, before=60, after=60, cap=600,
                         clip_audio=no_audio, source_audio=no_audio, source_info=no_audio, locate=no_audio,
                         clip_captions=lambda: tmp_path / "clip", source_captions=lambda vid: tmp_path / vid,
                         locate_text=lambda _c, s: weak if s.name == "AAAAAAAAAAA" else strong)
    assert decision["method"] == "caption_match"
    assert decision["source_url"].endswith("BBBBBBBBBBB")
    assert decision["section"] == "0:14:00-0:16:40"
    assert decision["scenes"] == [{"clip_start": 0.0, "clip_end": 40.0, "stream_start": 900.0, "stream_end": 940.0}]
