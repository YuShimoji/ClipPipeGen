"""Run python -m scripts.measure_reference_scenes on cached reference traces (JSON to stdout)."""

import hashlib
import json
from pathlib import Path

from src.integrations.asset_fetch.locate_clip_text import scenes
from src.pipeline.subtitle_import import (
    _clip_rolling_caption_ends,
    _parse_youtube_json3,
    _strip_caption_annotations,
)

CLIPS = ("SNv1zRChA4o", "WrLXHQDFJ_4", "Zvr8Ltv8UCo", "cB0O_W4_JVM", "1Z_mUhCn5CU")


def captions(path):
    rows, _, _ = _parse_youtube_json3(
        json.loads(path.read_bytes()), segment_review_status="unreviewed"
    )
    rows, _, _ = _strip_caption_annotations(rows)
    _clip_rolling_caption_ends(rows)
    if not rows:
        raise ValueError(f"No speech captions in {path}")
    return [(round(r["start_seconds"] * 1000), round(r["end_seconds"] * 1000)) for r in rows]


def edge(seconds, spans):
    t = round(seconds * 1000)
    nearest = min((v for pair in spans for v in pair), key=lambda v: (abs(t - v), v))
    return {
        "time_s": seconds,
        "inside_caption": any(a < t < b for a, b in spans),
        "nearest_boundary_ms": nearest,
        "offset_ms": t - nearest,
    }


def measure(clip_id):
    root = Path("episodes/_trace") / clip_id
    trace = root / "decision.json"
    doc = json.loads(trace.read_bytes())
    d = doc["decision"]
    if doc["clip"]["id"] != clip_id or d["method"] != "caption_match" or not d["scenes"]:
        raise ValueError(f"Missing caption match for {clip_id}")
    source = d["evidence"]["video_id"]
    match = next(m for m in d["tried"] if m["video_id"] == source and m["rule"] == "caption_match")
    if scenes(match) != d["scenes"] or any(w["length"] != 20 for w in match["windows"]):
        raise ValueError(f"Unexpected trace windows for {clip_id}")
    paths = {k: sorted(root.glob(f"{stem}.ja*.json3"))[0]
             for k, stem in (("clip", "clip"), ("stream", f"source_{source}"))}
    tracks = {k: captions(p) for k, p in paths.items()}
    duration = doc["clip"]["duration"]
    rows = []
    for i, s in enumerate(d["scenes"]):
        row = {"index": i + 1, "backward": i > 0 and s["stream_start"] < d["scenes"][i-1]["stream_start"]}
        for k, spans in tracks.items():
            a, b = s[k + "_start"], s[k + "_end"]
            row[k] = {"length_s": b - a, "start": edge(a, spans), "end": edge(b, spans)}
        row["clip_overrun_s"] = max(0, s["clip_end"] - duration)
        rows.append(row)
    return {
        "clip_id": clip_id, "source_id": source, "clip_duration_s": duration,
        "input_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in [trace, *paths.values()]},
        "found_share": match["found_share"], "scene_count": len(rows),
        "chronological": not any(r["backward"] for r in rows),
        "stream_span_s": max(s["stream_end"] for s in d["scenes"]) - min(s["stream_start"] for s in d["scenes"]),
        "scenes": rows,
    }


if __name__ == "__main__":
    print(json.dumps({
        "window_s": 20, "stream_bin_s": 10,
        "method": {
            "length_s": "照合窓の両端の差。未照合部分を含み得る。実尺を超えた量は clip_overrun_s。",
            "backward": "直前の場面より元配信の開始が早い。重なりだけでは逆行としない。",
            "inside_caption": "音タグを除き重複末尾を次の開始に縮めたJSON3字幕の開区間内。発話途中の代理値。",
            "offset_ms": "場面端 − 同じ時間軸で最も近い字幕の開始または終了。同距離なら早い側。正は字幕境界より後。",
            "caption_error_ms": None,
            "limits": "音声正解がなく字幕自体の時刻誤差は不明。窓のずれと分離推定できない。実際の発話切断、笑いの間、伝わり方は測定不能。",
        },
        "clips": [measure(c) for c in CLIPS],
    }, ensure_ascii=False, indent=2))
