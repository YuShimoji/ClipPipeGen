"""Propose one chronological exchange from the selected source's subtitle cues."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from uuid import uuid4

from .cut_generation import _rank_windows, _speech_islands, _window
from .cut_selection_packet import _speech_seconds
from .episode_selection import current_version, load_selection

ROLES = ("setup", "reaction", "reply", "afterglow")
REACTION = re.compile(r"^(?:え+[っぇー~、!?！？]|うそ|まじ|マジ|なんで|どうして|すご|やば|うわ|おお|あれ|ほんと|本当|へえ)|[!?！？]")
REPLY = re.compile(r"^(?:いや|だって|でも|そう|うん|はい|違う|ちがう|それ|だから|ないよ|あるよ|確かに|もちろん|なるほど)")
TAIL = re.compile(r"^(?:笑|[wｗ]{2,}|[あはハ]{3,}|なるほど|確かに|そうそう|よかった|面白|おもしろ|ありがとう|良かった)")
FILLER = re.compile(r"(?:えーと|えっと|あの|その|うーん)[〜~ー、。…]*$")


TOPIC = re.compile(r"^(?:(?:じゃあ|では)?[、 ]*(?:まず|続いて)|次の(?:話|お題|質問|コーナー)|話(?:は|が)変わ|ところで|それはさておき)")
OPEN = re.compile(r"(?:たら|なら|ので|けど|から|って|あって|して|という|ながら|[、,])$")
CLOSED = re.compile(r"(?:[。！？!?]|です|ます|でした|ました|だよ|だね|だな|よね|ない|かった|った)$")
ASIDE = re.compile(r"^(?:スパチャ(?:読み|ありがとう)|チャンネル登録|高評価よろしく|音量(?:調整|大丈夫)|マイク(?:の)?テスト|配信設定)")
FEEDBACK = re.compile(r"^(?:わかった|分かった|了解|助か|よし[っ！!]|やった[！!ー]|そうだね|そうだよね|そうなんだ|そうか|そっか|すごい|なるほど)")


def _blocks(cues, all_cues):
    # Simultaneous captions form a barrier, not a gap that we can silently remove.
    for island in _speech_islands(cues, gap_threshold_seconds=2.0):
        block = []
        for cue in island:
            overlap = any(other["id"] != cue["id"] and other["start_seconds"] < cue["end_seconds"]
                          and other["end_seconds"] > cue["start_seconds"] for other in all_cues)
            if overlap or TOPIC.search(cue["text"]):
                if block:
                    yield block
                block = []
            if not overlap:
                block.append(cue)
        if block:
            yield block


def _omission(cue, previous):
    text = cue["text"]
    if not text or FILLER.fullmatch(text):
        return "空の字幕・言いよどみ"
    if ASIDE.search(text):
        return "配信運営についての挿話"
    if previous and text == previous["text"] and not REACTION.search(text) and not TAIL.search(text):
        return "直前と同文の繰り返し"
    return None


def _terms(rows):
    return set(re.findall(r"[一-龥ァ-ヶー]{2,}", " ".join(c["text"] for c in rows)))


def _context(block, i):
    """Stop before a self-contained stretch with a different recurring subject."""
    anchor = block[i]
    left, right = i, i + 1
    while left and anchor["start_seconds"] - block[left - 1]["start_seconds"] <= 45:
        left -= 1
    while right < len(block) and block[right]["end_seconds"] - anchor["end_seconds"] <= 50:
        right += 1
    core = _terms(block[max(left, i - 3):min(right, i + 5)])
    if core:
        for j in range(i - 4, left + 4, -1):
            prior = _terms(block[j - 5:j - 2]) & _terms(block[j - 2:j + 1])
            if prior and not core.intersection(_terms(block[j - 5:j + 1])):
                left = j + 1
                break
        for j in range(i + 5, right - 5):
            following = _terms(block[j:j + 3]) & _terms(block[j + 3:j + 6])
            if following and not core.intersection(_terms(block[j:j + 6])) and not OPEN.search(block[j - 1]["text"]):
                right = j
                break
    while left < i and left and OPEN.search(block[left - 1]["text"]):
        left += 1
    while right < len(block) and OPEN.search(block[right - 1]["text"]):
        right += 1
    return block[left:right]


def _exchange(block, i):
    anchor = block[i]
    if not REACTION.search(anchor["text"]) or ASIDE.search(anchor["text"]):
        return
    rows, omitted = [], {}
    for cue in _context(block, i):
        why = _omission(cue, rows[-1] if rows else None)
        if why:
            omitted[cue["id"]] = why
        else:
            rows.append(cue)
    # Do not strand a conditional at the end of the available source.
    while rows and OPEN.search(rows[-1]["text"]):
        rows.pop()
    if anchor not in rows or rows[0] == anchor:
        return
    pivot = rows.index(anchor)
    reply = next((j for j in range(pivot + 1, len(rows))
                  if rows[j]["start_seconds"] - anchor["end_seconds"] <= 10
                  and REPLY.search(rows[j]["text"]) and not TAIL.search(rows[j]["text"])), None)
    turns = [("setup", rows[:pivot], "反応に先立つ発話とその前提。"),
             ("reaction", rows[pivot:reply], "疑問・驚き・強調の表現とそれに続く発話。")]
    if reply is not None:
        tail = next((j for j in range(reply + 1, len(rows))
                     if not OPEN.search(rows[j - 1]["text"])
                     and (TAIL.search(rows[j]["text"]) or FEEDBACK.search(rows[j]["text"]))), None)
        turns.append(("reply", rows[reply:tail], "同意・否定・説明の表現とその続き。返しの相手は字幕だけでは不確か。"))
        if tail is not None:
            turns.append(("afterglow", rows[tail:], f'返しの後の「{rows[tail]["text"]}」に笑い・納得・感想の表現がある。'))
    if not CLOSED.search(rows[-1]["text"]):
        role, group, reason = turns[-1]
        turns[-1] = role, group, reason + "末尾で文が完結したかは字幕だけでは不確か。"
    window = _window(rows)
    window.update(turns=turns, omitted=omitted,
                  speech_seconds=_speech_seconds(rows, window["start_seconds"], window["end_seconds"]))
    return window


def _candidates(cues, all_cues):
    windows = [w for block in _blocks(cues, all_cues) for i in range(1, len(block))
               if (w := _exchange(block, i))]
    return _rank_windows(windows, topic="", target_duration_seconds=90)


def propose_plan(version, subtitles, *, duration=math.inf, choose=1):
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
        "made_by": "propose-edit-plan", "rule_version": "2",
        "event": "", "segments": [], "excluded": [], "missing_roles": list(ROLES), "candidates": [],
    }
    ranked = []
    for use in version["uses"]:
        lower, upper = use.get("source_range") or (0, math.inf)
        eligible = [c for c in cues if lower <= c["start_seconds"] and c["end_seconds"] <= min(upper, duration)]
        ranked.extend(_candidates(eligible, cues))
    ranked.sort(key=lambda w: (-len(w["turns"]), -w["score"], -w["speech_seconds"], w["start_seconds"]))
    if not ranked:
        plan["insufficient_evidence"] = "同じ発話のまとまりに、字幕を分断せずに残せる発端と反応の組がない。"
        return plan

    best = ranked[0]
    distinct = []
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
        distinct.append(w)
        if rank == 5:
            break
    if not 1 <= choose <= len(distinct):
        raise ValueError(f"candidate {choose} is not in 1..{len(distinct)}")
    # Ranking and its reasons stay as measured; a person may still take a lower candidate.
    best = distinct[choose - 1]
    for item in plan["candidates"]:
        item["selected"] = item["rank"] == choose

    setup = best["turns"][0][1][-1]["text"]
    reaction = best["turns"][1][1][0]
    plan["event"] = f'「{setup}」に「{reaction["text"]}」と反応する。'
    for role, group, reason in best["turns"]:
        plan["missing_roles"].remove(role)
        for cue in group:
            start, end = cue["start_seconds"], cue["end_seconds"]
            previous = plan["segments"][-1] if plan["segments"] else None
            if previous:
                last = previous["source_range"][1]
                between = [c["id"] for c in cues if last <= c["start_seconds"] and c["end_seconds"] <= start]
                if between:
                    reasons = dict.fromkeys(best["omitted"][key] for key in between)
                    plan["excluded"].append({"source_range": [last, start], "subtitle_ids": between,
                                             "reason": "・".join(reasons) + "を除外。"})
                elif previous["role"] == role:
                    previous["source_range"][1] = end
                    previous["subtitle_ids"].append(cue["id"])
                    continue
                else:
                    previous["source_range"][1] = start  # retain nonverbal pauses
            plan["segments"].append({"role": role, "source_range": [start, end],
                                     "subtitle_ids": [cue["id"]], "reason": reason})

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


def write_plan(ep_dir: Path, *, base_dir: Path, probe_duration, choose=1):
    version = current_version(load_selection(ep_dir))
    if not version:
        raise ValueError("no current selection")
    pack = json.loads((ep_dir / "edit_pack.json").read_text(encoding="utf-8-sig"))
    if pack["episode_id"] != ep_dir.name:
        raise ValueError("edit pack episode mismatch")
    lengths = [probe_duration(base_dir / version["media"][role]["path"]) for role in ("video", "audio")]
    if any(n is None or not math.isfinite(n) or n <= 0 for n in lengths):
        raise ValueError("cannot determine selected media duration")
    plan = propose_plan(version, pack["subtitles"], duration=min(lengths), choose=choose)
    path = ep_dir / "edit_plans" / (plan["plan_id"] + ".json")
    path.parent.mkdir(exist_ok=True)
    with path.open("x", encoding="utf-8") as out:
        json.dump(plan, out, ensure_ascii=False, indent=2, allow_nan=False)
    return path, plan
