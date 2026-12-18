#!/usr/bin/env python3
"""Send log events to SENTINEL's ingestion API. Standard library only.

The API key is read from the SENTINEL_INGEST_KEY environment variable (not a
command-line flag, so it does not end up in shell history or process lists).

Two input formats:

  jsonl  One JSON object per line, already in SENTINEL's event shape:
         {"external_id": "...", "event_type": "login_failed",
          "source_ip": "203.0.113.7", "occurred_at": "2026-12-17T03:21:09Z",
          "account": "somchai"}

  sshd   OpenSSH lines from `journalctl -u ssh -o short-iso-precise`
         (or any log whose lines start with an ISO 8601 timestamp), e.g.
         2026-12-17T10:21:09.123456+0700 host sshd[812]: Failed password for invalid user admin from 203.0.113.7 port 55555 ssh2

Examples:
  export SENTINEL_INGEST_KEY=snt_...
  journalctl -u ssh -o short-iso-precise --since "1 hour ago" \\
    | python scripts/forward_logs.py --url https://sentinel.example.com --format sshd
  python scripts/forward_logs.py --url http://127.0.0.1:8000 --format jsonl events.jsonl
  python scripts/forward_logs.py --url http://127.0.0.1:8000 --format sshd --dry-run auth.log

Re-sending the same input is safe: every event carries a stable external_id and
SENTINEL reports repeats as "duplicate". Identical lines within one input get a
numeric suffix so they are not collapsed (use short-iso-precise to keep real
duplicates rare). Exit status: 0 all accepted or duplicate, 1 some rejected,
2 could not deliver.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone

LINE = re.compile(r"^(?P<ts>\S+)\s+\S+\s+sshd(?:\[\d+\])?:\s+(?P<msg>.*)$")
FAILED = re.compile(
    r"^Failed (?:password|publickey) for (?:invalid user )?(?P<user>\S+) from (?P<ip>\S+) port \d+"
)
ACCEPTED = re.compile(
    r"^Accepted (?:password|publickey|keyboard-interactive/pam) for (?P<user>\S+) from (?P<ip>\S+) port \d+"
)


def parse_sshd(line, seen):
    """Return an event dict for a recognised sshd line, otherwise None."""
    match = LINE.match(line.strip())
    if not match:
        return None
    message = match["msg"]
    for pattern, kind, reason in (
        (FAILED, "login_failed", "ssh_auth_failed"),
        (ACCEPTED, "login_success", None),
    ):
        found = pattern.match(message)
        if not found:
            continue
        try:
            when = datetime.fromisoformat(match["ts"])
        except ValueError:
            return None
        if when.tzinfo is None:
            return None  # a time zone is required; refuse to guess
        digest = hashlib.sha256(line.strip().encode()).hexdigest()[:40]
        seen[digest] += 1
        event = {
            "external_id": f"ssh-{digest}-{seen[digest]}",
            "event_type": kind,
            "source_ip": found["ip"],
            "occurred_at": when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "account": found["user"],
        }
        if reason:
            event["reason"] = reason
        return event
    return None


def parse_jsonl(line, seen):
    line = line.strip()
    if not line:
        return None
    try:
        value = json.loads(line)
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def post(url, key, events, timeout, retries):
    body = json.dumps({"events": events}).encode()
    request = urllib.request.Request(
        url.rstrip("/") + "/api/ingest/events",
        data=body,
        method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            retryable = error.code == 429 or error.code >= 500
            if not retryable or attempt == retries:
                detail = error.read().decode(errors="replace")[:200]
                raise RuntimeError(f"HTTP {error.code}: {detail}")
            wait = int(error.headers.get("Retry-After", "0") or 0) or 2**attempt
        except urllib.error.URLError as error:
            if attempt == retries:
                raise RuntimeError(f"Cannot reach SENTINEL: {error.reason}")
            wait = 2**attempt
        time.sleep(min(wait, 60))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", nargs="?", help="Input file (default: standard input)")
    parser.add_argument("--url", required=True, help="Base URL, e.g. https://sentinel.example.com")
    parser.add_argument("--format", choices=["jsonl", "sshd"], default="jsonl")
    parser.add_argument("--batch", type=int, default=100, help="Events per request (server maximum applies)")
    parser.add_argument("--timeout", type=float, default=20)
    parser.add_argument("--retries", type=int, default=3)
    parser.add_argument("--dry-run", action="store_true", help="Parse and print events without sending")
    args = parser.parse_args(argv)

    key = os.environ.get("SENTINEL_INGEST_KEY", "")
    if not key and not args.dry_run:
        print("Set SENTINEL_INGEST_KEY to your API key.", file=sys.stderr)
        return 2
    parse = parse_sshd if args.format == "sshd" else parse_jsonl
    source = open(args.file, encoding="utf-8", errors="replace") if args.file else sys.stdin

    seen, events, skipped = Counter(), [], 0
    with source:
        for line in source:
            event = parse(line, seen)
            if event is None:
                skipped += 1 if line.strip() else 0
            else:
                events.append(event)

    if args.dry_run:
        for event in events:
            print(json.dumps(event))
        print(f"{len(events)} events parsed, {skipped} lines skipped", file=sys.stderr)
        return 0

    totals = Counter()
    problems = []
    try:
        for start in range(0, len(events), args.batch):
            chunk = events[start : start + args.batch]
            result = post(args.url, key, chunk, args.timeout, args.retries)
            for name in ("accepted", "duplicates", "rejected"):
                totals[name] += result[name]
            problems += [
                f"line #{start + r['index'] + 1}: {r['reason']}"
                for r in result["results"]
                if r["status"] == "rejected"
            ]
    except RuntimeError as error:
        print(f"Delivery stopped: {error}", file=sys.stderr)
        print(dict(totals), file=sys.stderr)
        return 2
    print(
        f"accepted={totals['accepted']} duplicates={totals['duplicates']} "
        f"rejected={totals['rejected']} skipped_lines={skipped}"
    )
    for problem in problems[:20]:
        print("  " + problem, file=sys.stderr)
    return 1 if totals["rejected"] else 0


if __name__ == "__main__":
    sys.exit(main())
