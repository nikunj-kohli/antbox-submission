#!/usr/bin/env python3
"""Replay the event pack through the live webhook endpoint.

Reads every line of events/*.jsonl — including the malformed ones — and
POSTs it verbatim to /webhooks/events, exactly as the upstream webhooks
would have arrived. Safe to run any number of times: the service is
idempotent, so a second replay changes nothing.

Usage:
    python3 scripts/replay.py                      # whole pack
    python3 scripts/replay.py --url http://localhost:8000 --pack events
    python3 scripts/replay.py --file events/2026-10-05.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

PACK_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PACK = PACK_DIR / "events"
DEFAULT_URL = os.environ.get("WEBHOOK_URL", "http://localhost:8000")
TIMEOUT = 10


def iter_event_files(pack: Path):
    for path in sorted(pack.glob("*.jsonl")):
        yield path


def post_event(base_url: str, raw_line: bytes) -> tuple[int, dict]:
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/webhooks/events",
        data=raw_line,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read() or b"{}")
        except json.JSONDecodeError:
            return exc.code, {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=DEFAULT_URL,
                        help="base URL of the service (default: %(default)s)")
    parser.add_argument("--pack", default=str(DEFAULT_PACK),
                        help="directory of *.jsonl event files")
    parser.add_argument("--file", action="append", dest="files",
                        help="replay a single file instead of the whole pack")
    args = parser.parse_args()

    if args.files:
        files = [Path(f) for f in args.files]
    else:
        files = list(iter_event_files(Path(args.pack)))
    if not files:
        print(f"no event files found in {args.pack}", file=sys.stderr)
        return 2

    counts: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    total = 0

    for path in files:
        with open(path, "rb") as fh:
            for lineno, raw_line in enumerate(fh, start=1):
                raw_line = raw_line.strip()
                if not raw_line:
                    continue
                total += 1
                try:
                    status, body = post_event(args.url, raw_line)
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    print(f"{path.name}:{lineno}: connection failed: {exc}",
                          file=sys.stderr)
                    return 1

                outcome = body.get("status", f"http_{status}")
                counts[outcome] += 1
                if body.get("reason"):
                    reasons[body["reason"]] += 1

    print(f"replayed {total} events from {len(files)} file(s) -> {args.url}")
    for outcome, n in counts.most_common():
        print(f"  {outcome}: {n}")
    if reasons:
        print("dead-letter reasons:")
        for reason, n in reasons.most_common():
            print(f"  {reason}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
