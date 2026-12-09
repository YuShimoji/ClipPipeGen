"""ED-20: transcript -> cut selection packet for long streams.

The packet splits a transcript into chronological topic blocks at speech
pauses and lists observable signals per block (duration, speech density,
caption reaction tags such as ``[笑い]``, distinctive words, opening/closing
lines, overlap with existing edit_pack cuts).  It never selects, ranks for
acceptance, or edits anything: a human or agent chooses blocks and records
them with ``add-cut-candidate``.  Rights / production / publication stay
closed.
"""

from __future__ import annotations

import hashlib
import html
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

from .edit_pack import validate_edit_pack
from .transcript import validate_transcript


SCHEMA_VERSION = "clippipegen.cut_selection_packet.v1"
TAG_RE = re.compile(r"[\[［]([^\]］]{1,12})[\]］]")
WORD_RES = (
    re.compile(r"[゠-ヿー]{3,}"),  # katakana runs
    re.compile(r"[一-鿿々]{2,}"),  # kanji runs
    re.compile(r"[A-Za-z][A-Za-z0-9]{2,}"),  # latin words
)
STOP_WORDS = {
    "自分",
    "今日",
    "本当",
    "全然",
    "結構",
    "大丈夫",
    "一回",
    "感じ",
    "可能",
    "何か",
}


class CutSelectionPacketError(Exception):
    """Raised when the transcript cannot be turned into a selection packet."""


def build_cut_selection_packet(
    transcript: dict[str, Any],
    *,
    transcript_ref: dict[str, Any] | None = None,
    edit_pack: dict[str, Any] | None = None,
    edit_pack_path: str | None = None,
    gap_seconds: float = 3.0,
    min_block_seconds: float = 20.0,
    max_block_seconds: float = 120.0,
    keyword_count: int = 6,
    excerpt_lines: int = 3,
) -> dict[str, Any]:
    issues = validate_transcript(transcript)
    if issues:
        raise CutSelectionPacketError(
            "transcript invalid: " + ", ".join(f"{i.code}@{i.field}" for i in issues)
        )
    if gap_seconds < 0 or min_block_seconds <= 0 or max_block_seconds <= 0:
        raise CutSelectionPacketError("block parameters must be positive")
    if min_block_seconds >= max_block_seconds:
        raise CutSelectionPacketError("min_block_seconds must be < max_block_seconds")
    if edit_pack is not None:
        pack_issues = validate_edit_pack(edit_pack)
        if pack_issues:
            raise CutSelectionPacketError(
                "edit_pack invalid: "
                + ", ".join(f"{i.code}@{i.field}" for i in pack_issues)
            )
    if edit_pack is not None and edit_pack.get("episode_id") != transcript.get("episode_id"):
        raise CutSelectionPacketError(
            "episode_id mismatch: "
            f"transcript={transcript.get('episode_id')!r}, "
            f"edit_pack={edit_pack.get('episode_id')!r}"
        )

    segments = _eligible_segments(transcript)
    if not segments:
        raise CutSelectionPacketError("transcript has no usable text segments")
    groups = _split_blocks(
        segments,
        gap_seconds=gap_seconds,
        min_block_seconds=min_block_seconds,
        max_block_seconds=max_block_seconds,
    )
    keyword_table = _distinctive_words(groups, keyword_count)
    existing = _existing_cuts(edit_pack)
    pack_ref = edit_pack_path or "<edit_pack.json>"
    if any(ch.isspace() for ch in pack_ref):
        pack_ref = f'"{_shell_safe(pack_ref)}"'

    blocks: list[dict[str, Any]] = []
    previous_end: float | None = None
    for index, group in enumerate(groups, start=1):
        start = float(group[0]["start_seconds"])
        end = max(float(s["end_seconds"]) for s in group)
        duration = end - start
        texts = [str(s["text"]).strip() for s in group]
        plain = [TAG_RE.sub("", t).strip() for t in texts]
        chars = sum(len(t.replace(" ", "")) for t in plain)
        tags = Counter(tag for t in texts for tag in TAG_RE.findall(t))
        block_id = f"blk_{index:03d}"
        overlaps = [
            {"cut_id": cut_id, "selected": selected}
            for cut_id, cut_start, cut_end, selected in existing
            if min(end, cut_end) - max(start, cut_start) > 0.0
        ]
        lines = [t for t in plain if t]
        reason = f"{block_id} " + " / ".join(keyword_table[index - 1][:3])
        blocks.append(
            {
                "block_id": block_id,
                "start_seconds": round(start, 3),
                "end_seconds": round(end, 3),
                "duration_seconds": round(duration, 3),
                "gap_before_seconds": (
                    round(start - previous_end, 3) if previous_end is not None else None
                ),
                "segment_count": len(group),
                "segment_ids": [s.get("id") for s in group],
                "text_chars": chars,
                "chars_per_second": round(chars / duration, 2) if duration > 0 else 0.0,
                "speech_ratio": round(_speech_seconds(group, start, end) / duration, 3)
                if duration > 0
                else 0.0,
                "reaction_tags": dict(tags.most_common()),
                "distinctive_words": keyword_table[index - 1],
                "excerpt_head": lines[:excerpt_lines],
                "excerpt_tail": lines[-1:] if len(lines) > excerpt_lines else [],
                "existing_cuts": overlaps,
                "add_cut_candidate_command": (
                    "uv run python -m src.cli.main add-cut-candidate "
                    f"--edit-pack {pack_ref} --start-seconds {start:.3f} "
                    f"--end-seconds {end:.3f} --source manual "
                    f'--reason "{_shell_safe(reason)}" --select'
                ),
            }
        )
        previous_end = end

    total = float(segments[-1]["end_seconds"])
    return {
        "schema_version": SCHEMA_VERSION,
        "episode_id": transcript.get("episode_id"),
        "transcript": dict(transcript_ref or {}),
        "transcript_engine": (transcript.get("stt") or {}).get("engine"),
        "edit_pack": edit_pack_path,
        "params": {
            "gap_seconds": gap_seconds,
            "min_block_seconds": min_block_seconds,
            "max_block_seconds": max_block_seconds,
            "keyword_count": keyword_count,
            "excerpt_lines": excerpt_lines,
        },
        "totals": {
            "transcript_end_seconds": round(total, 3),
            "block_count": len(blocks),
            "segment_count": len(segments),
            "speech_seconds": round(
                sum(b["speech_ratio"] * b["duration_seconds"] for b in blocks), 3
            ),
        },
        "blocks": blocks,
        "boundaries": {
            "selection_owner": "human_or_agent_via_add_cut_candidate",
            "packet_selects_or_ranks_for_acceptance": False,
            "editorial_acceptance": False,
            "rights_clearance": False,
            "production_or_publication": False,
        },
    }


def render_cut_selection_html(packet: dict[str, Any]) -> str:
    blocks = packet["blocks"]
    total = max(float(packet["totals"]["transcript_end_seconds"]), 1.0)
    max_density = max((b["chars_per_second"] for b in blocks), default=1.0) or 1.0
    bar = "".join(
        '<a class="seg" href="#{id}" title="{id} {t} {d}" style="left:{left:.3f}%;'
        'width:{width:.3f}%;opacity:{op:.2f}"></a>'.format(
            id=b["block_id"],
            t=_clock(b["start_seconds"]),
            d=_clock(b["duration_seconds"]),
            left=100.0 * b["start_seconds"] / total,
            width=max(0.15, 100.0 * b["duration_seconds"] / total),
            op=0.25 + 0.75 * min(1.0, b["chars_per_second"] / max_density),
        )
        for b in blocks
    )
    rows = []
    for b in blocks:
        tags = " ".join(
            f"<span class=tag>{_e(k)}×{v}</span>" for k, v in b["reaction_tags"].items()
        )
        existing = " ".join(
            f"<span class=cut>{_e(c['cut_id'])}{'✓' if c['selected'] else ''}</span>"
            for c in b["existing_cuts"]
        )
        head = "<br>".join(_e(line) for line in b["excerpt_head"])
        tail = (
            f"<div class=tail>… {_e(b['excerpt_tail'][0])}</div>" if b["excerpt_tail"] else ""
        )
        rows.append(
            f'<tr id="{b["block_id"]}">'
            f'<td><label><input type=checkbox class=pick data-dur="{b["duration_seconds"]}" '
            f'data-cmd="{_e(b["add_cut_candidate_command"])}" '
            f'aria-label="{b["block_id"]} を選ぶ"> {b["block_id"]}</label></td>'
            f'<td class=num>{_clock(b["start_seconds"])}<br><span class=muted>'
            f"{_clock(b['duration_seconds'])}</span></td>"
            f'<td class=num>{b["chars_per_second"]:.1f}<br><span class=muted>'
            f"{round(100 * b['speech_ratio'])}%</span></td>"
            f"<td>{tags}</td>"
            f"<td>{_e('・'.join(b['distinctive_words']))}</td>"
            f"<td class=text>{head}{tail}</td>"
            f"<td>{existing}</td>"
            "</tr>"
        )
    totals = packet["totals"]
    return f"""<!doctype html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>cut 候補一覧 {_e(str(packet.get('episode_id') or ''))}</title>
<link rel="icon" href="data:,">
<style>
*{{box-sizing:border-box}}
body{{font-family:system-ui,"Yu Gothic UI",sans-serif;margin:0;padding:12px 12px 180px;background:#14161a;color:#e8e8e8;font-size:14px}}
h1{{font-size:17px;margin:0 0 4px}} .muted{{color:#9aa0a6;font-size:12px}}
.bar{{position:relative;height:22px;background:#23262c;border-radius:4px;margin:8px 0 12px}}
.seg{{position:absolute;top:0;bottom:0;background:#5aa9ff;border-right:1px solid #14161a}}
.seg:focus,.seg:hover{{background:#ffd166;opacity:1!important}}
.wrap{{overflow-x:auto}} table{{border-collapse:collapse;width:100%;min-width:900px}}
th,td{{border-bottom:1px solid #2c3036;padding:6px;vertical-align:top;text-align:left}}
th{{position:sticky;top:0;background:#1b1e23;font-weight:600;font-size:12px}}
td.num{{white-space:nowrap;font-variant-numeric:tabular-nums}} td.text{{max-width:520px}}
.tail{{color:#9aa0a6;margin-top:2px}} .tag,.cut{{display:inline-block;background:#2f3540;border-radius:3px;padding:0 4px;margin:1px;font-size:12px}}
.cut{{background:#3b4a2f}} tr:target{{outline:2px solid #ffd166}}
label{{display:inline-flex;gap:6px;align-items:center;min-height:32px;cursor:pointer;white-space:nowrap}}
input[type=checkbox]{{width:20px;height:20px}}
.tray{{position:fixed;left:0;right:0;bottom:0;background:#1b1e23;border-top:1px solid #3a3f47;padding:8px 12px}}
.tray textarea{{width:100%;height:96px;background:#0f1114;color:#e8e8e8;border:1px solid #3a3f47;font-family:Consolas,monospace;font-size:12px}}
button{{min-height:32px;padding:0 12px;margin-left:8px}}
</style></head><body>
<h1>cut 候補一覧（{totals['block_count']} ブロック / {_clock(totals['transcript_end_seconds'])}）</h1>
<div class=muted>episode {_e(str(packet.get('episode_id') or ''))} ・ transcript {_e(str(packet.get('transcript_engine') or ''))} ・
間 {packet['params']['gap_seconds']}s で区切り、{packet['params']['min_block_seconds']:g}〜{packet['params']['max_block_seconds']:g}s に収めた。
選ぶのは人か Agent。この一覧は選ばない。帯の濃さ＝発話密度、クリックで行へ移動。</div>
<div class=bar aria-label="配信全体のブロック配置">{bar}</div>
<div class=wrap><table>
<thead><tr><th>選ぶ</th><th>開始 / 尺</th><th>字/秒 / 発話</th><th>反応タグ</th><th>特徴語</th><th>冒頭（… 末尾）</th><th>既存 cut</th></tr></thead>
<tbody>
{''.join(rows)}
</tbody></table></div>
<div class=tray>
<div><strong>選択 <span id=count>0</span> 件・合計 <span id=total>0:00</span></strong>
<button type=button id=copy>コマンドをコピー</button>
<span class=muted id=copied></span></div>
<textarea id=cmds readonly aria-label="選んだブロックの add-cut-candidate コマンド"></textarea>
</div>
<script>
const picks=[...document.querySelectorAll('.pick')];
function fmt(s){{s=Math.round(s);const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=String(s%60).padStart(2,'0');return h?`${{h}}:${{String(m).padStart(2,'0')}}:${{x}}`:`${{m}}:${{x}}`;}}
function update(){{const on=picks.filter(p=>p.checked);document.getElementById('count').textContent=on.length;
document.getElementById('total').textContent=fmt(on.reduce((a,p)=>a+parseFloat(p.dataset.dur),0));
document.getElementById('cmds').value=on.map(p=>p.dataset.cmd).join('\\n');document.getElementById('copied').textContent='';}}
picks.forEach(p=>p.addEventListener('change',update));
document.getElementById('copy').addEventListener('click',async()=>{{const t=document.getElementById('cmds');
try{{await navigator.clipboard.writeText(t.value);}}catch(e){{t.select();document.execCommand('copy');}}
document.getElementById('copied').textContent='コピーしました';}});
</script>
</body></html>
"""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_packet(packet: dict[str, Any], output_dir: Path, *, force: bool = False) -> dict[str, Path]:
    json_path = output_dir / "cut_selection_packet.json"
    html_path = output_dir / "cut_selection_packet.html"
    if not force and (json_path.exists() or html_path.exists()):
        raise CutSelectionPacketError(
            f"packet already exists in {output_dir}; use --force to replace it"
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path.write_text(
        json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    html_path.write_text(render_cut_selection_html(packet), encoding="utf-8")
    return {"json": json_path, "html": html_path}


def _eligible_segments(transcript: dict[str, Any]) -> list[dict[str, Any]]:
    rows = [
        s
        for s in transcript.get("segments") or []
        if isinstance(s, dict)
        and s.get("review_status") != "rejected"
        and isinstance(s.get("text"), str)
        and s["text"].strip()
    ]
    return sorted(rows, key=lambda s: (float(s["start_seconds"]), float(s["end_seconds"])))


def _split_blocks(
    segments: list[dict[str, Any]],
    *,
    gap_seconds: float,
    min_block_seconds: float,
    max_block_seconds: float,
) -> list[list[dict[str, Any]]]:
    blocks: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_end = 0.0
    for segment in segments:
        start = float(segment["start_seconds"])
        if current:
            span = start - float(current[0]["start_seconds"])
            if start - current_end >= gap_seconds and span >= min_block_seconds:
                blocks.append(current)
                current = []
            elif float(segment["end_seconds"]) - float(current[0]["start_seconds"]) > max_block_seconds:
                cut = _best_split(current, min_block_seconds)
                blocks.append(current[:cut])
                current = current[cut:]
        current.append(segment)
        current_end = max(float(s["end_seconds"]) for s in current)
    if current:
        tail = float(current[-1]["end_seconds"]) - float(current[0]["start_seconds"])
        if blocks and tail < min_block_seconds:
            merged = blocks[-1] + current
            if (
                float(merged[-1]["end_seconds"]) - float(merged[0]["start_seconds"])
                <= max_block_seconds * 1.5
            ):
                blocks[-1] = merged
                return blocks
        blocks.append(current)
    return blocks


def _best_split(block: list[dict[str, Any]], min_block_seconds: float) -> int:
    """Index to split ``block`` at its widest pause after the minimum length."""

    origin = float(block[0]["start_seconds"])
    best_index = len(block)
    best_gap = -math.inf
    running_end = float(block[0]["end_seconds"])
    for index in range(1, len(block)):
        start = float(block[index]["start_seconds"])
        gap = start - running_end
        if start - origin >= min_block_seconds and gap >= best_gap:
            best_gap = gap
            best_index = index
        running_end = max(running_end, float(block[index]["end_seconds"]))
    return best_index


def _speech_seconds(group: list[dict[str, Any]], start: float, end: float) -> float:
    covered = 0.0
    cursor = start
    for segment in group:
        s = max(cursor, float(segment["start_seconds"]))
        e = min(end, float(segment["end_seconds"]))
        if e > s:
            covered += e - s
            cursor = e
    return covered


def _distinctive_words(groups: list[list[dict[str, Any]]], count: int) -> list[list[str]]:
    per_block = []
    document_frequency: Counter[str] = Counter()
    for group in groups:
        words: Counter[str] = Counter()
        for segment in group:
            text = TAG_RE.sub(" ", str(segment["text"]))
            for word_re in WORD_RES:
                words.update(
                    w for w in word_re.findall(text) if w not in STOP_WORDS
                )
        per_block.append(words)
        document_frequency.update(words.keys())
    total = len(groups)
    result = []
    for words in per_block:
        scored = sorted(
            (
                (freq * math.log((1 + total) / (1 + document_frequency[word])), word)
                for word, freq in words.items()
                if freq >= 2 or document_frequency[word] == 1
            ),
            key=lambda item: (-item[0], item[1]),
        )
        result.append([word for score, word in scored[:count] if score > 0])
    return result


def _existing_cuts(edit_pack: dict[str, Any] | None) -> list[tuple[str, float, float, bool]]:
    if not edit_pack:
        return []
    selected = set(edit_pack.get("selected_cut_ids") or [])
    return [
        (
            str(cut.get("id")),
            float(cut["start_seconds"]),
            float(cut["end_seconds"]),
            cut.get("id") in selected,
        )
        for cut in edit_pack.get("cut_candidates") or []
        if isinstance(cut, dict)
    ]


def _shell_safe(value: str) -> str:
    return re.sub(r'["`$\\]', "", value)


def _clock(seconds: float) -> str:
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"


def _e(value: str) -> str:
    return html.escape(value, quote=True)
