"""ED-14: offset estimation between recordings of the same event."""

from __future__ import annotations

import random
from array import array

import pytest

from src.pipeline import multicam_sync as ms

RATE = ms.SAMPLE_RATE


def _bursts(seed: int, duration: float, rate_per_second: float) -> list[tuple[float, float, float, int]]:
    rng = random.Random(seed)
    bursts = []
    t = 0.0
    while t < duration:
        t += rng.expovariate(rate_per_second)
        bursts.append((t, rng.uniform(0.08, 0.5), rng.uniform(800, 9000), rng.randrange(1 << 30)))
    return bursts


class _Track:
    """Recording = shared event sound shifted by ``offset`` + its own sound."""

    def __init__(self, shared, own, *, offset: float, gain: float, duration: float, hiss: int):
        self.shared = shared
        self.own = own
        self.offset = offset
        self.gain = gain
        self.duration = duration
        self.hiss = hiss

    def read(self, start: float, length: float) -> array:
        end = min(self.duration, start + length)
        count = max(0, int(round((end - start) * RATE)))
        out = [0.0] * count
        noise = random.Random(int(start * 1000) ^ self.hiss)
        for index in range(count):
            out[index] = noise.uniform(-self.hiss, self.hiss)
        # Recording time r shows event time r + offset.
        for bursts, gain, shift in ((self.shared, self.gain, self.offset), (self.own, 1.0, 0.0)):
            for begin, dur, amp, seed in bursts:
                rec_begin = begin - shift
                if rec_begin + dur < start or rec_begin > end:
                    continue
                rng = random.Random(seed)
                first = int(round((rec_begin - start) * RATE))
                for k in range(int(dur * RATE)):
                    value = rng.uniform(-amp, amp) * gain
                    position = first + k
                    if 0 <= position < count:
                        out[position] += value
        return array("h", (max(-32768, min(32767, int(v))) for v in out))


def _reader(tracks):
    return lambda source_id, start, length: tracks[source_id].read(start, length)


THRESHOLDS = ms.SyncThresholds(window_seconds=30.0, search_seconds=15.0, window_count=3)


def _setup(offset_b: float, offset_c: float):
    duration = 300.0
    shared = _bursts(1, duration + 60, 2.0)
    tracks = {
        "a": _Track(shared, _bursts(2, duration, 0.7), offset=0.0, gain=1.0, duration=duration, hiss=200),
        # b started offset_b seconds after a: event time t appears at b time t - offset_b.
        "b": _Track(shared, _bursts(3, duration, 0.7), offset=offset_b, gain=0.45, duration=duration, hiss=600),
        "c": _Track(shared, _bursts(4, duration, 0.7), offset=offset_c, gain=1.6, duration=duration, hiss=300),
    }
    sources = [
        {"source_id": "a", "duration_seconds": duration, "start_hint_epoch": 1000.0},
        {"source_id": "b", "duration_seconds": duration, "start_hint_epoch": 1000.0 + round(offset_b)},
        {"source_id": "c", "duration_seconds": duration, "start_hint_epoch": 1000.0 + round(offset_c)},
    ]
    return tracks, sources


def test_offsets_recovered_within_one_video_frame():
    tracks, sources = _setup(offset_b=7.38, offset_c=-4.06)
    result = ms.estimate_offsets(sources, reference_id="a", reader=_reader(tracks), thresholds=THRESHOLDS)
    by_id = {entry["source_id"]: entry for entry in result["sources"]}
    assert result["status"] == "aligned"
    assert by_id["b"]["offset_seconds"] == pytest.approx(7.38, abs=0.03)
    assert by_id["c"]["offset_seconds"] == pytest.approx(-4.06, abs=0.03)
    assert by_id["b"]["accepted_windows"] == 3


def test_wrong_start_hint_within_search_range_still_found():
    tracks, sources = _setup(offset_b=7.38, offset_c=-4.06)
    sources[1]["start_hint_epoch"] = 1000.0  # hint off by 7 s
    result = ms.estimate_offsets(sources, reference_id="a", reader=_reader(tracks), thresholds=THRESHOLDS)
    entry = next(e for e in result["sources"] if e["source_id"] == "b")
    assert entry["offset_seconds"] == pytest.approx(7.38, abs=0.03)


def test_unrelated_recording_is_not_aligned():
    duration = 300.0
    tracks = {
        "a": _Track(_bursts(10, duration, 2.0), [], offset=0.0, gain=1.0, duration=duration, hiss=200),
        "x": _Track(_bursts(11, duration, 2.0), [], offset=0.0, gain=1.0, duration=duration, hiss=200),
    }
    sources = [
        {"source_id": "a", "duration_seconds": duration},
        {"source_id": "x", "duration_seconds": duration},
    ]
    result = ms.estimate_offsets(sources, reference_id="a", reader=_reader(tracks), thresholds=THRESHOLDS)
    entry = next(e for e in result["sources"] if e["source_id"] == "x")
    assert result["status"] == "not_aligned"
    assert entry["status"] in {"insufficient_evidence", "inconsistent"}


def test_summary_marks_disagreeing_windows_inconsistent():
    windows = [
        {"reference_start_seconds": 0.0, "offset_seconds": 5.0, "coarse_peak": 0.6, "margin": 2.0},
        {"reference_start_seconds": 600.0, "offset_seconds": 5.5, "coarse_peak": 0.6, "margin": 2.0},
    ]
    summary = ms.summarize_windows(windows, ms.SyncThresholds())
    assert summary["status"] == "inconsistent"
    assert summary["drift_seconds_per_hour"] == pytest.approx(3.0)


def test_reference_must_be_listed_and_ids_unique():
    with pytest.raises(ms.MulticamSyncError):
        ms.estimate_offsets([{"source_id": "a", "duration_seconds": 300}], reference_id="z", reader=None)
    with pytest.raises(ms.MulticamSyncError):
        ms.estimate_offsets(
            [{"source_id": "a", "duration_seconds": 300}, {"source_id": "a", "duration_seconds": 300}],
            reference_id="a",
            reader=None,
        )


def test_window_starts_reject_short_recordings():
    with pytest.raises(ms.MulticamSyncError):
        ms.window_starts(100.0, 120.0, 3, guard=5.0)
    assert ms.window_starts(300.0, 30.0, 3, guard=15.0) == [15.0, 135.0, 255.0]


def test_voice_chat_bimodal_windows_need_a_wider_spread_and_report_the_midrange():
    def window(offset):
        return {"reference_start_seconds": 0.0, "offset_seconds": offset,
                "coarse_peak": 0.4, "fine_peak": 0.3, "margin": 3.0}

    offsets = [0.46, 0.20, 0.20, 0.42]
    strict = ms.summarize_windows([window(o) for o in offsets], ms.SyncThresholds())
    assert strict["status"] == "inconsistent"
    wide = ms.summarize_windows(
        [window(o) for o in offsets], ms.SyncThresholds(max_spread_seconds=0.3)
    )
    assert wide["status"] == "aligned"
    assert wide["offset_seconds"] == 0.31
    assert wide["midrange_offset_seconds"] == 0.33
    assert wide["spread_seconds"] == 0.26
