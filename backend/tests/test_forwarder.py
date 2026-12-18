"""The sample forwarder script: parsing and exit codes (no network)."""

import importlib.util
import json
from collections import Counter
from pathlib import Path
import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "forward_logs.py"
spec = importlib.util.spec_from_file_location("forward_logs", SCRIPT)
forward = importlib.util.module_from_spec(spec)
spec.loader.exec_module(forward)

FAILED = "2026-12-17T10:21:09.123456+0700 host sshd[812]: Failed password for invalid user admin from 203.0.113.7 port 55555 ssh2"
OK = "2026-12-17T10:22:00.000000+0700 host sshd[813]: Accepted publickey for somchai from 2001:db8::7 port 4022 ssh2: RSA SHA256:abc"


def test_failed_password_line():
    event = forward.parse_sshd(FAILED, Counter())
    assert event["event_type"] == "login_failed" and event["account"] == "admin"
    assert event["source_ip"] == "203.0.113.7"
    assert event["occurred_at"] == "2026-12-17T03:21:09.123456Z"  # converted to UTC
    assert event["reason"] == "ssh_auth_failed"


def test_accepted_line_with_ipv6():
    event = forward.parse_sshd(OK, Counter())
    assert event["event_type"] == "login_success" and event["source_ip"] == "2001:db8::7"
    assert "reason" not in event


@pytest.mark.parametrize(
    "line",
    [
        "",
        "garbage",
        "2026-12-17T10:21:09+0700 host sshd[1]: Connection closed by 203.0.113.7 port 5 [preauth]",
        "2026-12-17T10:21:09 host sshd[1]: Failed password for root from 203.0.113.7 port 5 ssh2",  # no time zone
        "not-a-date host sshd[1]: Failed password for root from 203.0.113.7 port 5 ssh2",
    ],
)
def test_unrecognised_or_unsafe_lines_are_skipped(line):
    assert forward.parse_sshd(line, Counter()) is None


def test_ids_are_stable_and_identical_lines_are_not_collapsed():
    first, second = Counter(), Counter()
    a = [forward.parse_sshd(FAILED, first) for _ in range(2)]
    b = [forward.parse_sshd(FAILED, second) for _ in range(2)]
    assert a[0]["external_id"] != a[1]["external_id"]
    assert [e["external_id"] for e in a] == [e["external_id"] for e in b]
    assert all(len(e["external_id"]) <= 100 for e in a)


def test_jsonl_only_accepts_objects():
    assert forward.parse_jsonl('{"a": 1}', Counter()) == {"a": 1}
    assert forward.parse_jsonl("[1]", Counter()) is None
    assert forward.parse_jsonl("not json", Counter()) is None


def test_dry_run_prints_events_and_needs_no_key(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("SENTINEL_INGEST_KEY", raising=False)
    path = tmp_path / "auth.log"
    path.write_text(FAILED + "\n" + OK + "\nirrelevant\n", encoding="utf-8")
    assert forward.main(["--url", "http://x", "--format", "sshd", "--dry-run", str(path)]) == 0
    captured = capsys.readouterr()
    assert len([json.loads(x) for x in captured.out.splitlines()]) == 2
    assert "2 events parsed, 1 lines skipped" in captured.err


def test_missing_key_is_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("SENTINEL_INGEST_KEY", raising=False)
    path = tmp_path / "e.jsonl"
    path.write_text("{}\n", encoding="utf-8")
    assert forward.main(["--url", "http://x", str(path)]) == 2
    assert "SENTINEL_INGEST_KEY" in capsys.readouterr().err
