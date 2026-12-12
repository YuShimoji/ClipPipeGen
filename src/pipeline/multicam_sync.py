"""ED-14 multi-participant time sync.

Several participants stream the same event, each from their own camera and
starting a few seconds or minutes apart. Their recordings share sound (voice
chat, teammates' voices, game events) but are mixed differently, so the
waveforms do not match sample for sample. This module estimates, for each
recording, the offset that maps the reference recording's time onto it:

    time_in_recording_i = time_in_reference - offset_i

``offset_i`` is positive when recording ``i`` started later than the
reference. The estimate compares onset strength (the rise of log energy
between frames), which survives different gains and mixes better than the
raw waveform. A coarse search over a wide window finds the lag; a fine search
at frame resolution refines it. Several windows across the recording are
measured independently, and the recording counts as aligned only when they
agree.

Everything here is pure Python on 16-bit mono PCM. Decoding the media into
PCM is the caller's job (see ``src.integrations.render.multicam_director``).
"""

from __future__ import annotations

import math
import operator
from array import array
from dataclasses import dataclass
from typing import Callable, Sequence

SCHEMA_VERSION = "clippipegen.ed14.multicam_sync.v1"
SAMPLE_RATE = 8000
FRAME_SAMPLES = 160  # 20 ms
FRAME_SECONDS = FRAME_SAMPLES / SAMPLE_RATE
COARSE_FACTOR = 5  # 100 ms coarse frames
FINE_SEARCH_SECONDS = 0.3

PcmReader = Callable[[str, float, float], array]


class MulticamSyncError(ValueError):
    """Raised when inputs cannot be measured at all."""


@dataclass(frozen=True)
class SyncThresholds:
    window_seconds: float = 120.0
    search_seconds: float = 90.0
    window_count: int = 5
    min_peak: float = 0.25
    min_margin: float = 1.25
    max_spread_seconds: float = 0.12
    min_accepted_windows: int = 2

    def as_dict(self) -> dict[str, float | int]:
        return {
            "window_seconds": self.window_seconds,
            "search_seconds": self.search_seconds,
            "window_count": self.window_count,
            "min_peak": self.min_peak,
            "min_margin": self.min_margin,
            "max_spread_seconds": self.max_spread_seconds,
            "min_accepted_windows": self.min_accepted_windows,
        }


def frame_log_energy(samples: Sequence[int], frame: int = FRAME_SAMPLES) -> list[float]:
    """Log mean-square energy for each whole frame."""

    count = len(samples) // frame
    energies: list[float] = []
    for index in range(count):
        chunk = samples[index * frame : (index + 1) * frame]
        energy = sum(map(operator.mul, chunk, chunk)) / frame
        energies.append(math.log(energy + 1.0))
    return energies


def onset_strength(log_energy: Sequence[float]) -> list[float]:
    """Positive rise of log energy between consecutive frames."""

    if not log_energy:
        return []
    out = [0.0]
    for previous, current in zip(log_energy, log_energy[1:]):
        rise = current - previous
        out.append(rise if rise > 0.0 else 0.0)
    return out


def downsample_max(values: Sequence[float], factor: int) -> list[float]:
    return [max(values[i : i + factor]) for i in range(0, len(values) - factor + 1, factor)]


def _centered(values: Sequence[float]) -> tuple[list[float], float]:
    mean = sum(values) / len(values)
    centered = [value - mean for value in values]
    norm = math.sqrt(sum(map(operator.mul, centered, centered)))
    return centered, norm


def correlation_by_lag(
    reference: Sequence[float], other: Sequence[float], lags: range
) -> list[tuple[int, float]]:
    """Normalized correlation of ``reference`` against ``other[lag:lag+len]``.

    The other slice is mean-removed per lag, so a constant level difference
    between recordings does not move the result.
    """

    size = len(reference)
    if size < 2:
        raise MulticamSyncError("reference window is too short to correlate")
    ref, ref_norm = _centered(reference)
    if ref_norm == 0.0:
        return [(lag, 0.0) for lag in lags]
    prefix = [0.0]
    prefix_sq = [0.0]
    for value in other:
        prefix.append(prefix[-1] + value)
        prefix_sq.append(prefix_sq[-1] + value * value)
    results: list[tuple[int, float]] = []
    for lag in lags:
        if lag < 0 or lag + size > len(other):
            continue
        window = other[lag : lag + size]
        total = prefix[lag + size] - prefix[lag]
        total_sq = prefix_sq[lag + size] - prefix_sq[lag]
        variance = total_sq - total * total / size
        if variance <= 1e-12:
            results.append((lag, 0.0))
            continue
        # sum(ref * (window - mean)) == sum(ref * window) because ref is centered.
        dot = sum(map(operator.mul, ref, window))
        results.append((lag, dot / (ref_norm * math.sqrt(variance))))
    return results


def _peak_and_margin(scores: list[tuple[int, float]], exclusion: int) -> tuple[int, float, float]:
    best_lag, best = max(scores, key=lambda item: item[1])
    rivals = [score for lag, score in scores if abs(lag - best_lag) > exclusion]
    second = max(rivals) if rivals else 0.0
    margin = best / second if second > 1e-9 else math.inf
    return best_lag, best, margin


def estimate_window_offset(
    reference_pcm: Sequence[int],
    other_pcm: Sequence[int],
    *,
    reference_start: float,
    other_start: float,
) -> dict[str, float]:
    """Offset for one window: reference time minus the matching other time.

    ``other_pcm`` must cover the reference window plus the search range on
    both sides. Both start times are seconds within their own recordings.
    """

    ref_onset = onset_strength(frame_log_energy(reference_pcm))
    other_onset = onset_strength(frame_log_energy(other_pcm))
    if len(ref_onset) < COARSE_FACTOR * 4 or len(other_onset) < len(ref_onset):
        raise MulticamSyncError("window audio is shorter than the reference window")

    ref_coarse = downsample_max(ref_onset, COARSE_FACTOR)
    other_coarse = downsample_max(other_onset, COARSE_FACTOR)
    coarse_scores = correlation_by_lag(
        ref_coarse, other_coarse, range(0, len(other_coarse) - len(ref_coarse) + 1)
    )
    if not coarse_scores:
        raise MulticamSyncError("no overlapping lag to measure")
    exclusion = int(round(1.0 / (FRAME_SECONDS * COARSE_FACTOR)))
    coarse_lag, coarse_peak, margin = _peak_and_margin(coarse_scores, exclusion)

    centre = coarse_lag * COARSE_FACTOR
    reach = int(round(FINE_SEARCH_SECONDS / FRAME_SECONDS))
    fine_scores = correlation_by_lag(
        ref_onset, other_onset, range(max(0, centre - reach), centre + reach + 1)
    )
    fine_lag, fine_peak = max(fine_scores, key=lambda item: item[1]) if fine_scores else (centre, coarse_peak)
    matched_other_time = other_start + fine_lag * FRAME_SECONDS
    return {
        "reference_start_seconds": round(reference_start, 3),
        "offset_seconds": round(reference_start - matched_other_time, 3),
        "coarse_peak": round(coarse_peak, 4),
        "fine_peak": round(fine_peak, 4),
        "margin": round(margin, 3) if math.isfinite(margin) else 999.0,
    }


def window_starts(duration: float, window: float, count: int, guard: float) -> list[float]:
    """Evenly spread window starts that keep ``guard`` seconds from both ends."""

    first = guard
    last = duration - window - guard
    if last < first:
        raise MulticamSyncError(
            f"recording of {duration:.1f}s is too short for {window:.0f}s windows"
        )
    if count <= 1:
        return [round((first + last) / 2, 3)]
    step = (last - first) / (count - 1)
    return [round(first + step * index, 3) for index in range(count)]


def _linear_slope(points: list[tuple[float, float]]) -> float:
    if len(points) < 2:
        return 0.0
    mean_x = sum(x for x, _ in points) / len(points)
    mean_y = sum(y for _, y in points) / len(points)
    denom = sum((x - mean_x) ** 2 for x, _ in points)
    if denom == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in points) / denom


def summarize_windows(
    windows: list[dict[str, float]], thresholds: SyncThresholds
) -> dict[str, object]:
    accepted = []
    for window in windows:
        ok = window["coarse_peak"] >= thresholds.min_peak and window["margin"] >= thresholds.min_margin
        window["accepted"] = ok
        if ok:
            accepted.append(window)
    offsets = sorted(window["offset_seconds"] for window in accepted)
    summary: dict[str, object] = {
        "accepted_windows": len(accepted),
        "measured_windows": len(windows),
        "offset_seconds": None,
        "spread_seconds": None,
        "drift_seconds_per_hour": None,
    }
    if len(accepted) < thresholds.min_accepted_windows:
        summary["status"] = "insufficient_evidence"
        return summary
    middle = len(offsets) // 2
    median = offsets[middle] if len(offsets) % 2 else (offsets[middle - 1] + offsets[middle]) / 2
    spread = offsets[-1] - offsets[0]
    slope = _linear_slope([(w["reference_start_seconds"], w["offset_seconds"]) for w in accepted])
    summary.update(
        offset_seconds=round(median, 3),
        midrange_offset_seconds=round((offsets[0] + offsets[-1]) / 2, 3),
        spread_seconds=round(spread, 3),
        drift_seconds_per_hour=round(slope * 3600, 3),
        status="aligned" if spread <= thresholds.max_spread_seconds else "inconsistent",
    )
    return summary


def estimate_offsets(
    sources: list[dict[str, object]],
    *,
    reference_id: str,
    reader: PcmReader,
    thresholds: SyncThresholds = SyncThresholds(),
) -> dict[str, object]:
    """Measure every non-reference source against the reference.

    Each source dict carries ``source_id``, ``duration_seconds`` and an
    optional ``start_hint_epoch`` (stream start, seconds since epoch) used as
    the centre of the search. ``reader(source_id, start, duration)`` returns
    16-bit mono PCM at ``SAMPLE_RATE``.
    """

    by_id = {str(source["source_id"]): source for source in sources}
    if reference_id not in by_id:
        raise MulticamSyncError(f"reference {reference_id!r} is not among the sources")
    if len(by_id) != len(sources):
        raise MulticamSyncError("source_id values must be unique")
    reference = by_id[reference_id]
    ref_duration = float(reference["duration_seconds"])
    starts = window_starts(
        ref_duration,
        thresholds.window_seconds,
        thresholds.window_count,
        guard=min(thresholds.search_seconds, ref_duration * 0.05),
    )
    ref_windows = {
        start: reader(reference_id, start, thresholds.window_seconds) for start in starts
    }

    results: list[dict[str, object]] = [
        {"source_id": reference_id, "offset_seconds": 0.0, "status": "reference", "windows": []}
    ]
    for source_id, source in by_id.items():
        if source_id == reference_id:
            continue
        guess = 0.0
        if source.get("start_hint_epoch") is not None and reference.get("start_hint_epoch") is not None:
            guess = float(source["start_hint_epoch"]) - float(reference["start_hint_epoch"])
        duration = float(source["duration_seconds"])
        windows: list[dict[str, float]] = []
        for start in starts:
            other_start = start - guess - thresholds.search_seconds
            other_end = start - guess + thresholds.window_seconds + thresholds.search_seconds
            other_start = max(0.0, other_start)
            other_end = min(duration, other_end)
            if other_end - other_start < thresholds.window_seconds:
                continue
            other_pcm = reader(source_id, other_start, other_end - other_start)
            try:
                windows.append(
                    estimate_window_offset(
                        ref_windows[start], other_pcm, reference_start=start, other_start=other_start
                    )
                )
            except MulticamSyncError:
                continue
        summary = summarize_windows(windows, thresholds)
        results.append(
            {
                "source_id": source_id,
                "offset_guess_seconds": round(guess, 3),
                **summary,
                "windows": windows,
            }
        )
    statuses = [entry["status"] for entry in results if entry["status"] != "reference"]
    return {
        "schema_version": SCHEMA_VERSION,
        "reference_source_id": reference_id,
        "sample_rate": SAMPLE_RATE,
        "frame_seconds": FRAME_SECONDS,
        "thresholds": thresholds.as_dict(),
        "status": "aligned" if statuses and all(s == "aligned" for s in statuses) else "not_aligned",
        "sources": results,
    }
