"""judge-output: accept or reject a rendered output by measured criteria, without waiting for a person.

Person's instruction (2026-12-20): 「採否は測れる基準で自動判定し、本人の採否を次へ進む
条件にしないでください」. The verdict is what the work proceeds on; a later
person's ``record-decision`` that differs is handled as an overturn
(``review-requests-status``).

Episode criteria (each ``pass`` / ``fail`` / ``not_measured``; accept = no ``fail`` and
``technical`` and ``clip_alignment`` measured):

  technical       render receipt succeeded, video and audio present, probed
                  duration within 0.5 s of the planned timeline
  clip_alignment  share of output seconds whose stream time falls in the
                  reference clip's scenes (``trace-clip-source`` decision
                  ``scenes``, padded 30 s), >= 0.5. A clip someone already
                  cut is the reference for what is worth watching in a stream.
  speech_density  share of output seconds covered by transcript segments, >= 0.6
                  (dead air is what a viewer drops on)
  length          60 s <= output <= 1.5 x the reference clip's duration

edit_verdict independently reports ED-22 checks. A failure rejects the edit,
and missing evidence without a failure leaves it not_measured.
speech_cut records distances to transcript segment boundaries in source
seconds. These observations do not determine either verdict.

Multicam artifacts use the ED-14 criteria: technical, sync, audio continuity
and length. Clip alignment and speech density do not apply to this mode.
"""

from __future__ import annotations

import argparse
import glob
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.integrations.render.multicam_judgment import judge_multicam
from src.pipeline import edit_plan, episode_selection, use_timeline

PAD = 30.0
MIN_ALIGNMENT = 0.5
MIN_SPEECH = 0.6
MAX_LENGTH_RATIO = 1.5
MIN_LENGTH = 60.0


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _overlap(a0: float, a1: float, ranges: list[tuple[float, float]]) -> float:
    return sum(max(0.0, min(a1, b1) - max(a0, b0)) for b0, b1 in ranges)


def _merge(ranges: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(ranges):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _section_start(ep: Path) -> float | None:
    for side in sorted(ep.glob("materials/src_video_*/*.json")):
        m = re.search(r'"download_section":\s*"\*?([0-9.]+)-', side.read_text(encoding="utf-8"))
        if m:
            return float(m.group(1))
    return None


def _source_video_id(ep: Path) -> str | None:
    for log in sorted(ep.glob("runs/make_*.json")):
        for s in _load(log).get("steps", []):
            argv = s.get("argv") or []
            if "--source-url" in argv:
                m = re.search(r"[?&]v=([A-Za-z0-9_-]{11})|youtu\.be/([A-Za-z0-9_-]{11})", argv[argv.index("--source-url") + 1])
                if m:
                    return m.group(1) or m.group(2)
    return None


def _roles(ep: Path, output_id: str, uses: list[dict[str, Any]]) -> dict[str, Any]:
    # Only the version bound to this render is evidence, never the latest proposal.
    try:
        doc = episode_selection.load_selection(ep) or {}
    except episode_selection.SelectionError as exc:
        return {"result": "not_measured", "why": str(exc)}
    version_id = next((o["selection_version"] for o in doc.get("outputs", [])
                       if o["output_id"] == output_id), None)
    version = next((v for v in doc.get("versions", []) if v["version_id"] == version_id), {})
    edit = version.get("edit") or {}
    if edit.get("op") != "apply_plan" or not uses:
        return {"result": "not_measured", "why": "no applied plan bound to this output"}
    segments = edit["plan"]["segments"]
    planned = [[round(t, 6) for t in s["source_range"]] for s in segments]
    if planned != [[u["source_start"], u["source_end"]] for u in uses]:
        return {"result": "not_measured", "why": "plan ranges differ from rendered timeline"}
    present = {s["role"] for s in segments}
    missing = [r for r in edit_plan.ROLES if r not in present]
    return {"result": "fail" if missing else "pass", "missing_roles": missing}


def _subtitle_integrity(folder: Path, receipt: dict[str, Any]) -> dict[str, Any]:
    # Both renderers persist map_subtitles checks. The live edit pack may have changed.
    checks = (receipt.get("subtitles") or {}).get("checks") or {}
    if not checks and receipt.get("production_render_receipt"):
        try:
            checks = _load(folder / "caption_readback.json").get("checks") or {}
        except (OSError, ValueError):
            return {"result": "not_measured", "why": "caption readback unavailable"}
    states = checks.get("state_counts") or {}
    overlaps, zero = checks.get("output_overlap_count"), checks.get("zero_length_count")
    partial = states.get("partially_outside", 0) + states.get("partially_excluded", 0)
    if overlaps or zero or partial:
        result = "fail"
    elif overlaps is None or zero is None or not (states.get("whole") or states.get("split_across_uses")):
        return {"result": "not_measured", "why": "no mapped subtitles or incomplete checks"}
    else:
        result = "pass"
    return {"result": result, "output_overlap_count": overlaps, "zero_length_count": zero,
            "partial_count": partial}


def _speech_cut(uses: list[dict[str, Any]], segments: list[tuple[float, float]]) -> dict[str, Any]:
    # CPG-018 found no reliable tolerance for scoring transcript offsets.
    if not uses or not segments:
        return {"result": "not_measured", "why": "no rendered uses" if not uses else "no transcript segments"}

    # Adjacent transcript segments share a real boundary lost by density merging.
    boundaries = [t for pair in segments for t in pair]

    def edge(t: float) -> dict[str, Any]:
        return {"source_seconds": t, "mid_speech": any(a < t < b for a, b in segments),
                "nearest_boundary_seconds": round(min(abs(t - b) for b in boundaries), 6)}

    cuts = []
    for left, right in zip(uses, uses[1:]):
        end, start = left["source_end"], right["source_start"]
        if abs(start - end) <= use_timeline.EPS:
            continue
        outgoing, incoming = edge(end), edge(start)
        cuts.append({"output_seconds": left.get("output_end"), "outgoing": outgoing, "incoming": incoming,
                     "mid_speech": outgoing["mid_speech"] or incoming["mid_speech"]})
    return {"result": "not_measured", "why": (
                "CPG-018: 10 s source grid and caption timing error confound the median "
                "start/end offsets (679.5/440 ms); no reliable speech boundary tolerance"),
            "basis": "transcript.json segments", "cuts": cuts,
            "mid_speech_count": sum(c["mid_speech"] for c in cuts),
            "opening": edge(uses[0]["source_start"]), "closing": edge(uses[-1]["source_end"])}


def _judge_edit(ep: Path, output_id: str, receipt: dict[str, Any],
                segments: list[tuple[float, float]]) -> dict[str, Any]:
    uses = (receipt.get("timeline") or {}).get("uses") or []
    # CPG-018: 48 scenes in five clips support checking discontinuity, not a
    # minimum scene count or gap duration. EPS is only use_timeline precision.
    # Two references reverse order; chronology is an ED-22 stage-one requirement.
    if uses:
        gaps = [b["source_start"] - a["source_end"] for a, b in zip(uses, uses[1:])]
        cuts = sum(abs(g) > use_timeline.EPS for g in gaps)
        conflicts = sum(g < -use_timeline.EPS for g in gaps)
        edited = {"result": "pass" if cuts else "fail", "discontinuities": cuts}
        order = {"result": "fail" if conflicts else "pass", "overlaps_or_reversals": conflicts}
    else:
        edited = order = {"result": "not_measured", "why": "no rendered uses"}
    criteria = {
        "edited": edited, "order": order,
        "speech_cut": _speech_cut(uses, segments),
        "subtitle_integrity": _subtitle_integrity(ep / "renders" / output_id, receipt),
        "roles": _roles(ep, output_id, uses),
    }
    results = {item["result"] for item in criteria.values()}
    verdict = "reject" if "fail" in results else "accept" if results == {"pass"} else "not_measured"
    return {"verdict": verdict, "criteria": criteria}


def judge(ep: Path, output_id: str, reference: dict[str, Any] | None, *, source_video_id: str | None = None) -> dict[str, Any]:
    receipt = _load(ep / "renders" / output_id / "render_receipt.json")
    timeline = receipt.get("timeline") or {}
    uses = timeline.get("uses") or []
    total = float(timeline.get("output_duration") or 0.0)
    probe = receipt.get("probe") or {}
    crit: dict[str, dict[str, Any]] = {}

    tech_ok = receipt.get("status") == "succeeded" and probe.get("has_video") and probe.get("has_audio") \
        and abs(float(probe.get("duration") or 0) - total) <= 0.5
    crit["technical"] = {"result": "pass" if tech_ok else "fail", "status": receipt.get("status"), "probe": probe, "planned_duration": total}

    decision = (reference or {}).get("decision") or {}
    scenes = decision.get("scenes") or []
    ref_vid = re.search(r"v=([A-Za-z0-9_-]{11})", decision.get("source_url") or "")
    vid = source_video_id or _source_video_id(ep)
    offset = _section_start(ep)
    if not scenes or offset is None:
        crit["clip_alignment"] = {"result": "not_measured", "why": "no reference scenes" if not scenes else "fetched section start unknown"}
    elif ref_vid and vid and ref_vid.group(1) != vid:
        crit["clip_alignment"] = {"result": "fail", "share": 0.0, "why": f"output is cut from {vid}, the clip's scenes are in {ref_vid.group(1)}"}
    else:
        ranges = _merge([(s["stream_start"] - PAD, s["stream_end"] + PAD) for s in scenes])
        inside = sum(_overlap(offset + u["source_start"], offset + u["source_end"], ranges) for u in uses)
        share = inside / total if total else 0.0
        crit["clip_alignment"] = {"result": "pass" if share >= MIN_ALIGNMENT else "fail", "share": round(share, 3), "threshold": MIN_ALIGNMENT,
                                  "section_start": offset, "stream_video_id": vid}

    tr_path = ep / "transcript.json"
    segments = []
    if tr_path.is_file() and uses:
        segments = [(float(s["start_seconds"]), float(s["end_seconds"])) for s in _load(tr_path).get("segments", [])]
        segs = _merge(segments)
        spoken = sum(_overlap(u["source_start"], u["source_end"], segs) for u in uses)
        share = spoken / total if total else 0.0
        crit["speech_density"] = {"result": "pass" if share >= MIN_SPEECH else "fail", "share": round(share, 3), "threshold": MIN_SPEECH}
    else:
        crit["speech_density"] = {"result": "not_measured", "why": "no transcript"}

    clip_dur = ((reference or {}).get("clip") or {}).get("duration")
    if clip_dur:
        ok = MIN_LENGTH <= total <= MAX_LENGTH_RATIO * float(clip_dur)
        crit["length"] = {"result": "pass" if ok else "fail", "seconds": round(total, 1), "max": round(MAX_LENGTH_RATIO * float(clip_dur), 1), "min": MIN_LENGTH}
    else:
        crit["length"] = {"result": "pass" if total >= MIN_LENGTH else "fail", "seconds": round(total, 1), "min": MIN_LENGTH}

    failed = [k for k, v in crit.items() if v["result"] == "fail"]
    unmeasured = [k for k in ("technical", "clip_alignment") if crit[k]["result"] == "not_measured"]
    verdict = "accept" if not failed and not unmeasured else "reject"
    reason = "all measured criteria pass" if verdict == "accept" else "; ".join(
        [f"{k} failed" for k in failed] + [f"{k} not measured" for k in unmeasured])
    return {"schema_version": "clippipegen.output_judgment.v1", "episode": ep.name, "output_id": output_id,
            "verdict": verdict, "reason": reason, "criteria": crit, "judged_at": datetime.now(timezone.utc).isoformat(),
            "judged_by": "rule:judge-output.v1", "edit_verdict": _judge_edit(ep, output_id, receipt, segments)}


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="judge-output", description=__doc__.split("\n\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--episode-dir", type=Path)
    mode.add_argument("--multicam-artifact", type=Path, help="ED-14 build-multicam-director output folder")
    parser.add_argument("--output-id")
    parser.add_argument("--reference-decision", help="episodes/_trace/<clip>/decision.json from trace-clip-source (default: the one naming this episode's stream)")
    parser.add_argument("--source-video-id")
    args = parser.parse_args(argv)
    if args.multicam_artifact is not None:
        if any(value is not None for value in (args.output_id, args.reference_decision, args.source_video_id)):
            parser.error("--output-id, --reference-decision and --source-video-id require --episode-dir")
        if not args.multicam_artifact.is_dir():
            parser.error("--multicam-artifact must name an existing directory")
        result = judge_multicam(args.multicam_artifact)
        return _write_judgment(args.multicam_artifact, result)
    if args.output_id is None:
        parser.error("--output-id is required with --episode-dir")
    ep = args.episode_dir
    ref_path = Path(args.reference_decision) if args.reference_decision else None
    if ref_path is None:
        vid = args.source_video_id or _source_video_id(ep)
        for cand in sorted(glob.glob(str(ep.parent / "_trace" / "*" / "decision.json"))):
            if vid and vid in json.dumps(_load(Path(cand)).get("decision", {})):
                ref_path = Path(cand)
    result = judge(ep, args.output_id, _load(ref_path) if ref_path and ref_path.is_file() else None, source_video_id=args.source_video_id)
    result["reference_decision"] = ref_path.as_posix() if ref_path else None
    return _write_judgment(ep / "renders" / args.output_id, result)


def _write_judgment(folder: Path, result: dict[str, Any]) -> int:
    out = folder / "judgment.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    result["path"] = out.as_posix()
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
