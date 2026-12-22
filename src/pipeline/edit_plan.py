"""Propose one chronological exchange from the selected source's subtitle cues."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from uuid import uuid4

from .context_check import _cuts_through_segment
from .cut_generation import _rank_windows, _speech_islands, _window
from .cut_selection_packet import _speech_seconds
from .episode_selection import current_version, load_selection

ROLES = ("setup", "reaction", "reply", "afterglow")
REACTION = re.compile(r"^(?:え+[っぇー~、!?！？]|うそ|まじ|マジ|なんで|どうして|すご|やば|うわ|おお|あれ|ほんと|本当|へえ)|[!?！？]")
REPLY = re.compile(r"^(?:いや|だって|でも|そう|うん|はい|違う|ちがう|それ|だから|ないよ|あるよ|確かに|もちろん|なるほど)")
TAIL = re.compile(r"^(?:笑|[wｗ]{2,}|[あはハ]{3,}|なるほど|確かに|そうそう|よかった|面白|おもしろ|ありがとう|良かった)")
FILLER = re.compile(r"(?:えーと|えっと|あの|その|うーん)[〜~ー、。…]*$")


def _exchange(island, index):
    """Anchor at a reaction. Only immediate, marked turns can extend it."""
    setup, reaction = island[index - 1:index + 1]
    if FILLER.fullmatch(reaction["text"]) or FILLER.fullmatch(setup["text"]) or not REACTION.search(reaction["text"]):
        return []
    turns = [("setup", setup, "反応の直前にある発話。"),
             ("reaction", reaction, "疑問・驚き・強調の表現が続く。")]
    following = island[index + 1:index + 4]
    if following and FILLER.fullmatch(following[0]["text"]):
        following = following[1:]
    if following and REPLY.search(following[0]["text"]) and not TAIL.search(following[0]["text"]):
        turns.append(("reply", following[0], "同意・否定・説明の表現で応じる。返しの相手は字幕だけでは不確か。"))
        following = following[1:]
    if following and TAIL.search(following[0]["text"]):
        turns.append(("afterglow", following[0], "直後に笑い・納得・感想の表現がある。"))
    return turns


def _candidates(cues, all_cues):
    windows = []
    for island in _speech_islands(cues, gap_threshold_seconds=2.0):
        for i in range(1, len(island)):
            turns = _exchange(island, i)
            if not turns:
                continue
            # Short interjections often depend on the preceding proposition.
            first = i - 1
            while first > max(0, i - 3) and len("".join(c["text"] for c in island[first:i])) < 10:
                prior = island[first - 1]
                if FILLER.fullmatch(prior["text"]) or TAIL.search(prior["text"]):
                    break
                first -= 1
            context = island[first:i - 1]
            window = _window(context + [cue for _, cue, _ in turns])
            start, end = window["start_seconds"], window["end_seconds"]
            if end - start > 30:
                continue
            if any(a["end_seconds"] > b["start_seconds"]
                   for a, b in zip(window["segments"], window["segments"][1:])):
                continue
            # Do not split simultaneous captions, including cues just outside the use.
            boundaries = {t for cue in window["segments"] for t in (cue["start_seconds"], cue["end_seconds"])}
            if any(_cuts_through_segment(t, cue, 0) for cue in all_cues for t in boundaries):
                continue
            window["setup"] = context + [turns[0][1]]
            window["turns"] = turns
            window["speech_seconds"] = _speech_seconds(window["segments"], start, end)
            windows.append(window)
    return _rank_windows(windows, topic="", target_duration_seconds=10)


def propose_plan(version, subtitles, *, duration=math.inf):
    cues = []
    ids = set()
    for sub in subtitles:
        start, end = sub["start_seconds"], sub["end_seconds"]
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end):
            raise ValueError("invalid subtitle range")
        if not sub.get("id") or sub["id"] in ids:
            raise ValueError("missing or duplicate subtitle id")
        ids.add(sub["id"])
        cues.append({**sub, "text": (sub.get("text") or "").strip()})
    cues.sort(key=lambda c: c["start_seconds"])
    plan = {
        "schema_version": "clippipegen.edit_plan.v1", "plan_id": uuid4().hex,
        "base_version_id": version["version_id"],
        "media_sha256": {k: version["media"][k]["sha256"] for k in ("video", "audio")},
        "made_by": "propose-edit-plan", "rule_version": "1",
        "event": "", "segments": [], "excluded": [], "missing_roles": list(ROLES), "candidates": [],
    }
    ranked = []
    for use in version["uses"]:
        lower, upper = use.get("source_range") or (0, math.inf)
        eligible = [c for c in cues if c["text"] and lower <= c["start_seconds"] and c["end_seconds"] <= min(upper, duration)]
        ranked.extend(_candidates(eligible, cues))
    ranked.sort(key=lambda w: (-len(w["turns"]), -w["score"], -w["speech_seconds"], w["start_seconds"]))
    if not ranked:
        plan["insufficient_evidence"] = "同じ発話のまとまりに、字幕を分断せずに残せる発端と反応の組がない。"
        return plan

    best = ranked[0]
    for w in ranked:
        start, end = w["start_seconds"], w["end_seconds"]
        if any(start < c["source_range"][1] and end > c["source_range"][0] for c in plan["candidates"]):
            continue
        rank = len(plan["candidates"]) + 1
        if rank == 1:
            reason = "役割数、発話窓の得点、発話秒数、開始の早さの順で首位。"
        elif len(w["turns"]) < len(best["turns"]):
            reason = "首位より根拠のある役割が少ない。"
        elif w["score"] < best["score"]:
            reason = "役割数は同じだが、尺・文字密度などの得点が首位より低い。"
        elif w["speech_seconds"] < best["speech_seconds"]:
            reason = "同点で、首位より発話秒数が短い。"
        else:
            reason = "同点・同じ発話秒数で、首位より開始が遅い。"
        plan["candidates"].append({
            "rank": rank, "selected": rank == 1, "source_range": [start, end],
            "subtitle_ids": w["source_segment_ids"], "roles": [r for r, _, _ in w["turns"]],
            "score": w["score"], "speech_seconds": w["speech_seconds"],
            "reason": reason,
        })
        if rank == 5:
            break

    setup = "／".join(c["text"] for c in best["setup"])
    reaction = best["turns"][1][1]
    plan["event"] = f'「{setup}」に「{reaction["text"]}」と反応する。'
    for role, cue, reason in best["turns"]:
        start, end = cue["start_seconds"], cue["end_seconds"]
        evidence = [cue["id"]]
        if role == "setup":
            start = best["start_seconds"]
            evidence = [c["id"] for c in best["setup"]]
        if plan["segments"]:
            previous = plan["segments"][-1]["source_range"]
            between = [c for c in cues if previous[1] <= c["start_seconds"] and c["end_seconds"] <= start]
            if between:
                plan["excluded"].append({"source_range": [previous[1], start],
                                         "subtitle_ids": [c["id"] for c in between],
                                         "reason": "やり取りの根拠にならない言いよどみ・空の字幕。"})
            else:
                previous[1] = start  # Preserve the pause, including possible nonverbal reactions.
        plan["segments"].append({"role": role, "source_range": [start, end],
                                 "subtitle_ids": evidence, "reason": reason})
        plan["missing_roles"].remove(role)

    ranges = [u["source_range"] for u in version["uses"] if u.get("source_range")]
    lower = min((r[0] for r in ranges), default=0)
    upper = max((r[1] for r in ranges), default=math.inf)
    for before in (True, False):
        edge = best["start_seconds"] if before else best["end_seconds"]
        outside = [c for c in cues if lower <= c["start_seconds"] < duration and c["end_seconds"] <= upper
                   and (c["end_seconds"] <= edge if before else c["start_seconds"] >= edge)]
        if outside:
            bounds = [outside[0]["start_seconds"], edge] if before else [edge, min(duration, max(c["end_seconds"] for c in outside))]
            plan["excluded"].append({"source_range": bounds, "subtitle_ids": [c["id"] for c in outside],
                                     "reason": "選んだ発端より前の発話。" if before else "選んだやり取りの後の発話。"})
    plan["excluded"].sort(key=lambda e: e["source_range"])
    return plan


def write_plan(ep_dir: Path, *, base_dir: Path, probe_duration):
    version = current_version(load_selection(ep_dir))
    if not version:
        raise ValueError("no current selection")
    pack = json.loads((ep_dir / "edit_pack.json").read_text(encoding="utf-8-sig"))
    if pack["episode_id"] != ep_dir.name:
        raise ValueError("edit pack episode mismatch")
    lengths = [probe_duration(base_dir / version["media"][role]["path"]) for role in ("video", "audio")]
    if any(n is None or not math.isfinite(n) or n <= 0 for n in lengths):
        raise ValueError("cannot determine selected media duration")
    plan = propose_plan(version, pack["subtitles"], duration=min(lengths))
    path = ep_dir / "edit_plans" / (plan["plan_id"] + ".json")
    path.parent.mkdir(exist_ok=True)
    with path.open("x", encoding="utf-8") as out:
        json.dump(plan, out, ensure_ascii=False, indent=2, allow_nan=False)
    return path, plan
