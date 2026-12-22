"""Use-id timeline for one selection version (stage one, unit 3a).

A selection version (``episode_selection.json``) lists ``uses``: each stable
use id consumes one half-open source range ``[start, end)`` of the adopted
video + synchronized audio. Uses play in list order, back to back, so

    output_start(use) = sum of the lengths of the uses before it
    output time       = output_start + (source time - source_start)

This module is pure: it builds that timeline, maps source <-> output in both
directions, applies the editor's interval edits (set a range = trim/extend
the head or tail, cut an interior gap = split the use, restore a gap = merge
the two uses back), and maps source-time subtitles onto every use they touch.

Subtitles are *not* assigned to a single "best overlap" cut: a cue that
crosses a use boundary is shown in each use it overlaps, and what falls into
an excluded gap is reported, so the editor sees what a cut hides before
rendering. Nothing here reads rights / sidecar values or approves anything.
"""

from __future__ import annotations

import copy
from typing import Any

EPS = 1e-6
# A cue that starts or ends within this many seconds of a use boundary is
# listed for listening (speech or laughter may be clipped at the cut).
BOUNDARY_NEAR_SEC = 0.30


class TimelineError(ValueError):
    """Raised when an edit cannot be applied. ``code`` names why."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


# ---------- timeline ----------


def build_timeline(uses: list[dict[str, Any]]) -> dict[str, Any]:
    """Resolve each use to its output range. Every use needs an explicit range."""
    rows = []
    cursor = 0.0
    seen: set[str] = set()
    for use in uses:
        use_id = str(use.get("use_id") or "")
        if not use_id or use_id in seen:
            raise TimelineError("bad_use_id", f"use ids must be present and unique: {use_id!r}")
        seen.add(use_id)
        rng = use.get("source_range")
        if rng is None:
            raise TimelineError("range_unknown", f"{use_id} has no explicit source_range; set one first")
        start, end = float(rng[0]), float(rng[1])
        if start < 0 or end - start <= EPS:
            raise TimelineError("bad_range", f"{use_id} source_range must satisfy 0 <= start < end: {rng}")
        length = end - start
        rows.append(
            {
                "use_id": use_id,
                "source_start": _r(start),
                "source_end": _r(end),
                "output_start": _r(cursor),
                "output_end": _r(cursor + length),
                "length": _r(length),
            }
        )
        cursor += length
    return {"uses": rows, "output_duration": _r(cursor)}


def source_to_output(timeline: dict[str, Any], source_time: float) -> list[dict[str, Any]]:
    """Every output position that plays ``source_time`` (several when reused, none when excluded)."""
    hits = []
    for row in timeline["uses"]:
        if row["source_start"] - EPS <= source_time < row["source_end"] - EPS:
            hits.append({"use_id": row["use_id"], "output_time": _r(row["output_start"] + source_time - row["source_start"])})
    return hits


def output_to_source(timeline: dict[str, Any], output_time: float) -> dict[str, Any] | None:
    """The use and source time playing at ``output_time`` (``None`` past the end)."""
    for row in timeline["uses"]:
        if row["output_start"] - EPS <= output_time < row["output_end"] - EPS:
            return {"use_id": row["use_id"], "source_time": _r(row["source_start"] + output_time - row["output_start"])}
    return None


# ---------- edits ----------


def _plan_ranges(items: Any, lower: float, upper: float) -> list[tuple[float, float]]:
    if not isinstance(items, list):
        raise TimelineError("bad_plan", "segments and excluded must be arrays")
    ranges = []
    for item in items:
        pair = item.get("source_range") if isinstance(item, dict) else None
        if not isinstance(pair, list) or len(pair) != 2 or not all(
            type(t) in (int, float) and lower <= t <= upper for t in pair
        ):
            raise TimelineError("bad_range", f"expected two source seconds within {lower}..{upper}: {pair}")
        start, end = pair
        if end - start <= EPS or (ranges and start < ranges[-1][1]):
            raise TimelineError("bad_range", f"empty, reversed or overlapping source range: {pair}")
        ranges.append((start, end))
    return ranges


def _apply_plan(version: dict[str, Any], plan: dict[str, Any], duration: float):
    """Replace the selection within its source envelope, keeping each interior gap reversible."""
    bounds = [u["source_range"] for u in version["uses"] if u.get("source_range")]
    lower = min((r[0] for r in bounds), default=0)
    upper = min(duration, max((r[1] for r in bounds), default=duration))
    ranges = _plan_ranges(plan.get("segments"), lower, upper)
    if not ranges:
        raise TimelineError("bad_plan", "need at least one segment")
    excluded = plan.get("excluded", [])
    omitted = _plan_ranges(excluded, lower, upper)
    for a, b in omitted:
        if any(a < end and start < b for start, end in ranges):
            raise TimelineError("bad_range", "excluded interval overlaps a selected segment")

    uses, gaps = [], []
    state = {
        "uses": uses, "excluded": gaps,
        "issued_use_ids": version.get("issued_use_ids") or [u["use_id"] for u in version["uses"]],
        "issued_gap_ids": version.get("issued_gap_ids") or [g["gap_id"] for g in version.get("excluded", [])],
    }
    for segment, (start, end) in zip(plan["segments"], ranges):
        if segment.get("role") not in ("setup", "reaction", "reply", "afterglow"):
            raise TimelineError("bad_plan", "unknown segment role")
        use_id = _next_use_id(state)
        use = {"use_id": use_id, "roles": ["video", "audio"], "source_range": [start, end]}
        if uses:
            left = uses[-1]
            previous = left["source_range"][1]
            use["split_from"] = left["use_id"]
            if previous < start:
                reasons = [str(item["reason"]) for item, (a, b) in zip(excluded, omitted)
                           if previous <= a and b <= start and item.get("reason")]
                gaps.append({"gap_id": _next_gap_id(state), "source_range": [previous, start],
                             "between": [left["use_id"], use_id], "reason": " / ".join(reasons)})
        uses.append(use)
    return uses, gaps


def apply_edit(version: dict[str, Any], edit: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Return ``(uses, excluded, change)`` after one edit; ``version`` is not modified.

    Edits (``op``):
    - ``apply_plan``: validated plan identity and measured media duration.
    - ``set_range``: ``use_id``, ``start``, ``end`` — trim or extend the head / tail.
    - ``cut_gap``: ``use_id``, ``start``, ``end`` — drop an interior gap; the use is
      split and the part after the gap gets a new stable use id.
    - ``restore_gap``: ``gap_id`` — put an excluded gap back (merges the two uses).
    """
    uses = [dict(u) for u in copy.deepcopy(version.get("uses") or [])]
    excluded = [dict(g) for g in copy.deepcopy(version.get("excluded") or [])]
    op = edit.get("op")
    reason = str(edit.get("reason") or "")
    if op == "apply_plan":
        uses, excluded = _apply_plan(version, edit["plan"], edit["duration"])
        change = {"op": op, "plan": edit["plan"], "reason": reason}
    elif op == "set_range":
        use = _find_use(uses, edit.get("use_id"))
        start, end = float(edit["start"]), float(edit["end"])
        if start < 0 or end - start <= EPS:
            raise TimelineError("bad_range", f"need 0 <= start < end, got {start}..{end}")
        for gap in excluded:
            if use["use_id"] in gap.get("between", []) and _overlaps(start, end, *gap["source_range"]):
                raise TimelineError("overlaps_gap", f"{gap['gap_id']} is excluded inside that range; restore it first")
        before = use.get("source_range")
        use["source_range"] = [_r(start), _r(end)]
        use.pop("recheck", None)
        change = {"op": op, "use_id": use["use_id"], "before": before, "after": use["source_range"], "reason": reason}
    elif op == "cut_gap":
        use = _find_use(uses, edit.get("use_id"))
        if use.get("source_range") is None:
            raise TimelineError("range_unknown", f"{use['use_id']} has no explicit source_range; set one first")
        u_start, u_end = use["source_range"]
        g_start, g_end = float(edit["start"]), float(edit["end"])
        if not (u_start + EPS < g_start and g_end < u_end - EPS and g_end - g_start > EPS):
            raise TimelineError("gap_not_interior", f"gap {g_start}..{g_end} must lie strictly inside {u_start}..{u_end}")
        new_id = _next_use_id(version)
        idx = uses.index(use)
        use["source_range"] = [u_start, _r(g_start)]
        uses.insert(idx + 1, {"use_id": new_id, "roles": list(use.get("roles") or ["video", "audio"]), "source_range": [_r(g_end), u_end], "split_from": use["use_id"]})
        gap_id = _next_gap_id(version)
        excluded.append({"gap_id": gap_id, "source_range": [_r(g_start), _r(g_end)], "between": [use["use_id"], new_id], "reason": reason})
        change = {"op": op, "use_id": use["use_id"], "new_use_id": new_id, "gap_id": gap_id, "gap": [_r(g_start), _r(g_end)], "reason": reason}
    elif op == "restore_gap":
        gap = next((g for g in excluded if g.get("gap_id") == edit.get("gap_id")), None)
        if gap is None:
            raise TimelineError("unknown_gap", f"no excluded gap {edit.get('gap_id')!r} in this version")
        left_id, right_id = gap["between"]
        left, right = _find_use(uses, left_id), _find_use(uses, right_id)
        li, ri = uses.index(left), uses.index(right)
        g_start, g_end = gap["source_range"]
        if ri != li + 1 or abs(left["source_range"][1] - g_start) > EPS or abs(right["source_range"][0] - g_end) > EPS:
            raise TimelineError(
                "not_adjacent",
                f"{left_id} and {right_id} were moved or trimmed since {gap['gap_id']} was cut; set their ranges back first",
            )
        left["source_range"] = [left["source_range"][0], right["source_range"][1]]
        uses.remove(right)
        excluded.remove(gap)
        # The next gap and split now follow the survivor of the merge.
        for other in excluded:
            if other["between"][0] == right_id:
                other["between"][0] = left_id
        for use in uses:
            if use.get("split_from") == right_id:
                use["split_from"] = left_id
        change = {"op": op, "gap_id": gap["gap_id"], "merged_into": left_id, "removed_use_id": right_id, "reason": reason}
    else:
        raise TimelineError("unknown_op", f"unknown edit op: {op!r}")
    build_timeline(uses)  # validates the result
    return uses, excluded, change


def _find_use(uses: list[dict[str, Any]], use_id: Any) -> dict[str, Any]:
    use = next((u for u in uses if u.get("use_id") == use_id), None)
    if use is None:
        raise TimelineError("unknown_use", f"no use {use_id!r} in this version")
    return use


def _next_use_id(version: dict[str, Any]) -> str:
    # Ids are never reused, even across branches: count every id the document has issued.
    issued = set(version.get("issued_use_ids") or []) | {u["use_id"] for u in version.get("uses") or []}
    n = max([int(i.split("_")[-1]) for i in issued if i.split("_")[-1].isdigit()] or [0]) + 1
    return f"use_{n:03d}"


def _next_gap_id(version: dict[str, Any]) -> str:
    issued = set(version.get("issued_gap_ids") or []) | {g["gap_id"] for g in version.get("excluded") or []}
    n = max([int(i.split("_")[-1]) for i in issued if i.split("_")[-1].isdigit()] or [0]) + 1
    return f"gap_{n:03d}"


# ---------- subtitles ----------


def map_subtitles(timeline: dict[str, Any], subtitles: list[dict[str, Any]], excluded: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Place source-time subtitles on the output timeline, one segment per use touched.

    Returns ``cues`` (per subtitle: state and output segments), ``segments``
    (flat, in output order), ``boundary_listen`` (cues near a use boundary)
    and ``checks`` (overlaps / zero-length / lost text counts).
    """
    excluded = excluded or []
    cues = []
    segments = []
    for sub in subtitles:
        s, e = float(sub["start_seconds"]), float(sub["end_seconds"])
        segs = []
        for row in timeline["uses"]:
            lo, hi = max(s, row["source_start"]), min(e, row["source_end"])
            if hi - lo > EPS:
                seg = {
                    "subtitle_id": sub.get("id"),
                    "use_id": row["use_id"],
                    "source_start": _r(lo),
                    "source_end": _r(hi),
                    "output_start": _r(row["output_start"] + lo - row["source_start"]),
                    "output_end": _r(row["output_start"] + hi - row["source_start"]),
                    "text": sub.get("text", ""),
                }
                segs.append(seg)
        shown = sum(x["source_end"] - x["source_start"] for x in _union_source(segs))
        in_gaps = [g["gap_id"] for g in excluded if _overlaps(s, e, *g["source_range"])]
        if not segs:
            state = "excluded" if in_gaps else "outside_uses"
        elif shown < (e - s) - EPS:
            state = "partially_excluded" if in_gaps else "partially_outside"
        elif len({x["use_id"] for x in segs}) > 1:
            state = "split_across_uses"
        else:
            state = "whole"
        cues.append({"subtitle_id": sub.get("id"), "source_range": [_r(s), _r(e)], "state": state, "gaps": in_gaps, "segments": segs})
        segments.extend(segs)
    segments.sort(key=lambda x: (x["output_start"], x["output_end"]))
    overlaps = [
        [a["subtitle_id"], b["subtitle_id"], a["output_end"], b["output_start"]]
        for a, b in zip(segments, segments[1:])
        if b["output_start"] < a["output_end"] - EPS
    ]
    boundaries = [(row["use_id"], row["output_end"]) for row in timeline["uses"][:-1]]
    listen = []
    for use_id, at in boundaries:
        near = sorted({seg["subtitle_id"] for seg in segments if abs(seg["output_end"] - at) <= BOUNDARY_NEAR_SEC or abs(seg["output_start"] - at) <= BOUNDARY_NEAR_SEC})
        if near:
            listen.append({"after_use_id": use_id, "output_time": at, "subtitle_ids": near})
    counts: dict[str, int] = {}
    for cue in cues:
        counts[cue["state"]] = counts.get(cue["state"], 0) + 1
    return {
        "cues": cues,
        "segments": segments,
        "boundary_listen": listen,
        "checks": {
            "state_counts": counts,
            "output_overlap_count": len(overlaps),
            "output_overlaps": overlaps,
            "zero_length_count": sum(1 for x in segments if x["output_end"] - x["output_start"] <= EPS),
        },
    }


def _union_source(segs: list[dict[str, Any]]) -> list[dict[str, float]]:
    merged: list[dict[str, float]] = []
    for seg in sorted(segs, key=lambda x: x["source_start"]):
        if merged and seg["source_start"] <= merged[-1]["source_end"] + EPS:
            merged[-1]["source_end"] = max(merged[-1]["source_end"], seg["source_end"])
        else:
            merged.append({"source_start": seg["source_start"], "source_end": seg["source_end"]})
    return merged


def _overlaps(a0: float, a1: float, b0: float, b1: float) -> bool:
    return min(a1, b1) - max(a0, b0) > EPS


def _r(value: float) -> float:
    return round(float(value), 6)
