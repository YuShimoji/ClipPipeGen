"""Find archived streams before creating an Episode."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from src.integrations.asset_fetch.stream_search import search


def run(argv):
    parser = argparse.ArgumentParser(prog="search-streams", description=__doc__)
    parser.add_argument("--performer", required=True)
    parser.add_argument("--topic", default="")
    parser.add_argument("--start", default="", help="YYYY-MM-DD (JST)")
    parser.add_argument("--end", default="", help="YYYY-MM-DD (JST)")
    args = parser.parse_args(argv)
    try:
        report = search(**vars(args))
        path = Path("episodes/_search") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ.json")
        path.parent.mkdir(parents=True, exist_ok=True)
        report["path"] = path.as_posix()
        output = json.dumps(report, ensure_ascii=False, indent=2)
        with path.open("x", encoding="utf-8") as file:
            file.write(output)
    except (ValueError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(output)
    return 0 if report["ok"] else 1
