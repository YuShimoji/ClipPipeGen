"""Bounded YouTube stream discovery. Only public metadata crosses this boundary."""
from datetime import datetime, timedelta, timezone
import json
import re
import subprocess
import unicodedata

from .yt_dlp_video import discover_yt_dlp

JST = timezone(timedelta(hours=9))
LIMIT = 10


def metadata(target, *, listing):
    exe, _ = discover_yt_dlp()
    if not exe:
        raise ValueError("yt-dlp が見つかりません")
    flags = ["--flat-playlist", "--playlist-end", str(LIMIT)] if listing else ["--no-playlist"]
    proc = subprocess.run(
        [exe, "--ignore-config", "--skip-download", "--simulate", "--dump-single-json",
         "--encoding", "utf-8", *flags, "--", target],
        capture_output=True, encoding="utf-8", errors="replace", timeout=45,
    )
    if proc.returncode:
        raise ValueError(proc.stderr.strip()[-300:] or "yt-dlp failed")
    data = json.loads(proc.stdout)
    if not isinstance(data, dict):
        raise ValueError("メタデータ形式不明")
    if listing and not isinstance(data.get("entries"), list):
        raise ValueError("一覧を取得できません")
    if listing and proc.stderr.strip():
        data["listing_warning"] = proc.stderr.strip()[-300:]
    return data


def normalized(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


def search(performer, topic="", start="", end=""):
    """Dates are inclusive JST days. Channel discovery is limited to one matching uploader."""
    name, keyword = normalized(performer), normalized(topic)
    if not name or not (keyword or (start and end)):
        raise ValueError("出演者と、話題または開始日・終了日を入力してください")
    for day in (start, end):
        if day and datetime.strptime(day, "%Y-%m-%d").date().isoformat() != day:
            raise ValueError("日付は YYYY-MM-DD で入力してください")
    if start and end and start > end:
        raise ValueError("開始日は終了日以前にしてください")

    scopes, failures, excluded, candidates = [], [], [], []
    rows = {}
    query = f"ytsearch{LIMIT}:{performer} {topic}".strip()

    def collect(target):
        scope = {"target": target, "limit": LIMIT, "status": "failed"}
        scopes.append(scope)
        try:
            listing = metadata(target, listing=True)
            entries = listing["entries"]
            scope.update(status="searched", count=len(entries))
            if listing.get("listing_warning"):
                failures.append(f"{target} {listing['listing_warning']}")
            for row in entries:
                if not isinstance(row, dict) or not re.fullmatch(r"[\w-]{11}", row.get("id") or "", re.ASCII):
                    failures.append(f"{target} 配信ID不明")
                    continue
                rows.setdefault(row["id"], row)
        except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
            failures.append(f"{target} {exc}")

    collect(query)
    channel = next((row["channel_id"] for row in rows.values()
                    if name in normalized(row.get("channel") or row.get("uploader") or "")
                    and re.fullmatch(r"UC[\w-]{22}", row.get("channel_id") or "", re.ASCII)), None)
    if channel:
        collect(f"https://www.youtube.com/channel/{channel}/streams")
    else:
        scopes.append({"target": "チャンネル一覧（該当チャンネル未特定）", "status": "unsearched"})

    for vid, row in rows.items():
        url = f"https://www.youtube.com/watch?v={vid}"
        title = row.get("title") or ""
        if keyword and title and keyword not in normalized(title):
            excluded.append({"video_id": vid, "reason": "題名に話題なし"})
            continue
        try:
            if not (row.get("release_timestamp") and row.get("live_status") and title and row.get("channel")):
                row = metadata(url, listing=False)
                if row.get("id") != vid:
                    raise ValueError("配信ID不一致")
            title = row.get("title") or ""
            uploader = row.get("channel") or row.get("uploader") or ""
            status = row.get("live_status")
            if not status or not title or not uploader:
                raise ValueError("配信種別・題名・配信者の情報不足")
            reasons = []
            if status not in ("was_live", "post_live"):
                reasons.append("終了済み配信以外")
            if name not in normalized(uploader) and name not in normalized(title):
                reasons.append("出演者不一致")
            if keyword and keyword not in normalized(title):
                reasons.append("題名に話題なし")
            if reasons:
                excluded.append({"video_id": vid, "reason": "、".join(reasons)})
                continue
            stamp = row.get("release_timestamp")
            if not isinstance(stamp, (int, float)):
                raise ValueError("配信開始日時不明")
            when = datetime.fromtimestamp(stamp, JST).isoformat(timespec="seconds")
            if (start and when[:10] < start) or (end and when[:10] > end):
                excluded.append({"video_id": vid, "reason": "期間外"})
                continue
            matches = [("配信者" if name in normalized(uploader) else "題名") + f"に「{performer}」"]
            if keyword:
                matches.append(f"題名に「{topic}」")
            if start or end:
                matches.append("配信開始が指定期間内")
            candidates.append(dict(video_id=vid, url=url, title=title, channel=uploader,
                                   datetime=when, reason="、".join(matches)))
        except (ValueError, OSError, OverflowError, subprocess.TimeoutExpired) as exc:
            failures.append(f"{vid} {exc}")
    status = ("partial" if candidates else "failed") if failures else ("found" if candidates else "empty")
    return dict(ok=status != "failed", status=status, scopes=scopes, failures=failures,
                conditions=dict(performer=performer, topic=topic, start=start, end=end),
                excluded=excluded, candidates=candidates)
