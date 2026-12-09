"""export-transcript-review subcommand (ED-09b): transcript.json -> review TSV.

Open the TSV in a spreadsheet app, fill `corrected_text` / `review_status` /
`notes`, save as tab-separated text, then apply it with
`review-transcript --transcript ... --tsv <file>`.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src.pipeline.transcript import VALID_SEGMENT_REVIEW_STATUSES, load_transcript
from src.pipeline.transcript_review_tsv import export_review_tsv


def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="export-transcript-review",
        description="Write a spreadsheet-friendly review TSV (UTF-8 with BOM) from transcript.json.",
    )
    parser.add_argument("--transcript", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument(
        "--status",
        action="append",
        choices=sorted(VALID_SEGMENT_REVIEW_STATUSES),
        help="only segments with this review_status (repeatable); default all",
    )
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    output = Path(args.output)
    if output.exists() and not args.force:
        print(f"refusing to overwrite existing file: {output} (use --force)", file=sys.stderr)
        return 1
    try:
        transcript = load_transcript(args.transcript)
    except (OSError, ValueError) as exc:
        print(f"export-transcript-review failed: {exc}", file=sys.stderr)
        return 1
    count = export_review_tsv(transcript, output, statuses=args.status)
    print(f"created: {output}")
    print(f"rows: {count}")
    return 0
