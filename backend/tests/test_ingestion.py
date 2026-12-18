"""Log ingestion: API keys, validation, idempotency, limits and end-to-end detection."""

import hashlib
import json
import sys
import time
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from app.config import get_settings
from app.database import SessionLocal
from app.main import app
from app.models import Alert, AlertEvidence, IngestSource, SecurityEvent
from app.services.events import record_event


@pytest.fixture
def anon():
    """A caller with no cookies and no Origin header, like a real log forwarder."""
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def stamp(**delta):
    when = datetime.now(timezone.utc) - timedelta(**delta)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def ev(i=1, **fields):
    base = {
        "external_id": f"evt-{i}",
        "event_type": "login_failed",
        "source_ip": "203.0.113.7",
        "occurred_at": stamp(minutes=1),
        "account": f"user{i}",
    }
    base.update(fields)
    return base


def make_source(admin, name="company-idp"):
    response = admin.post("/api/settings/ingest-sources", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def push(anon, key, events, **kwargs):
    return anon.post(
        "/api/ingest/events",
        json={"events": events},
        headers={"Authorization": f"Bearer {key}"},
        **kwargs,
    )


def count(model, *where):
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model).where(*where))


def rule_ids():
    with SessionLocal() as db:
        return sorted(db.scalars(select(Alert.rule_id)).all())


# ---------- source and key management ----------


def test_key_is_shown_once_and_only_its_hash_is_stored(logged):
    created = make_source(logged)
    key = created["api_key"]
    assert key.startswith("snt_") and len(key) > 30
    assert created["key_prefix"] == key[:12] and created["active"] is True
    listing = logged.get("/api/settings/ingest-sources")
    assert listing.status_code == 200
    assert key not in listing.text and "api_key" not in listing.text
    with SessionLocal() as db:
        row = db.scalar(select(IngestSource))
        assert row.key_hash == hashlib.sha256(key.encode()).hexdigest()
        stored = " ".join(str(getattr(row, c.name)) for c in IngestSource.__table__.columns)
        assert key not in stored


def test_only_admins_manage_sources(client):
    assert client.get("/api/settings/ingest-sources").status_code == 401
    from conftest import sign_in

    sign_in(client, "analyst")
    assert client.get("/api/settings/ingest-sources").status_code == 403
    assert client.post("/api/settings/ingest-sources", json={"name": "x"}).status_code == 403
    assert client.post("/api/settings/ingest-sources/1/revoke").status_code == 403


@pytest.mark.parametrize("name", ["", "bad/name", " leading", "x" * 41, "semi;colon"])
def test_source_name_validation(logged, name):
    assert logged.post("/api/settings/ingest-sources", json={"name": name}).status_code == 422


def test_duplicate_name_and_active_source_cap(logged, monkeypatch):
    make_source(logged, "alpha")
    assert logged.post("/api/settings/ingest-sources", json={"name": "alpha"}).status_code == 409
    monkeypatch.setattr("app.routers.settings.MAX_ACTIVE_SOURCES", 1)
    assert logged.post("/api/settings/ingest-sources", json={"name": "beta"}).status_code == 409


def test_revoke_blocks_key_keeps_events_and_is_audited_once(logged, anon):
    source = make_source(logged)
    assert push(anon, source["api_key"], [ev(1)]).json()["accepted"] == 1
    for _ in range(2):
        response = logged.post(f"/api/settings/ingest-sources/{source['id']}/revoke")
        assert response.status_code == 200 and response.json()["active"] is False
    assert logged.post("/api/settings/ingest-sources/999/revoke").status_code == 404
    assert push(anon, source["api_key"], [ev(2)]).status_code == 401
    assert count(SecurityEvent, SecurityEvent.source_id == source["id"]) == 1
    listed = logged.get("/api/settings/ingest-sources").json()[0]
    assert listed["event_count"] == 1 and listed["revoked_at"]
    with SessionLocal() as db:
        revoked = [
            e
            for e in db.scalars(select(SecurityEvent).where(SecurityEvent.event_type == "privilege_changed"))
            if e.metadata_json.get("reason") == "ingest_source_revoked"
        ]
        assert len(revoked) == 1


# ---------- authentication ----------


def test_bad_keys_all_get_the_same_401(logged, anon):
    source = make_source(logged)
    bodies = set()
    for header in [None, "Bearer", "Bearer nope", "Basic abc", "Bearer " + "x" * 500, "bearer " + source["api_key"][:-1]]:
        headers = {"Authorization": header} if header else {"Origin": "http://testserver"}
        response = anon.post("/api/ingest/events", json={"events": [ev()]}, headers=headers)
        assert response.status_code in (401, 403)
        if response.status_code == 401:
            bodies.add(response.text)
            assert response.headers["www-authenticate"] == "Bearer"
    assert len(bodies) == 1


def test_session_cookie_never_authenticates_ingestion(logged):
    # `logged` carries a valid admin cookie, CSRF token and Origin.
    response = logged.post("/api/ingest/events", json={"events": [ev()]})
    assert response.status_code == 401
    assert count(SecurityEvent, SecurityEvent.source_id.is_not(None)) == 0


def test_origin_exemption_is_limited_to_the_ingest_path(logged, anon):
    key = make_source(logged)["api_key"]
    assert push(anon, key, [ev()]).status_code == 200  # no Origin needed with a key
    # No Bearer header: the ordinary Origin rule applies, even on the ingest path.
    assert anon.post("/api/ingest/events", json={"events": [ev()]}).status_code == 403
    # A Bearer header does not unlock Origin checks anywhere else.
    other = anon.post(
        "/api/auth/login",
        json={"username": "admin", "password": "x"},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert other.status_code == 403
    slash = anon.post(
        "/api/ingest/events/",
        json={"events": [ev(2)]},
        headers={"Authorization": f"Bearer {key}"},
    )
    assert slash.status_code == 403


def test_failed_key_attempts_are_audited_at_a_low_rate_and_throttled(anon):
    codes = [
        anon.post(
            "/api/ingest/events",
            json={"events": [ev()]},
            headers={"Authorization": "Bearer wrong-key"},
        ).status_code
        for _ in range(32)
    ]
    assert codes[:30] == [401] * 30 and codes[30:] == [429, 429]
    with SessionLocal() as db:
        audited = [
            e
            for e in db.scalars(select(SecurityEvent).where(SecurityEvent.event_type == "unauthorized_access"))
            if e.metadata_json.get("reason") == "invalid_ingest_key"
        ]
        assert len(audited) == 5


def test_per_key_rate_limit(logged, anon, monkeypatch):
    monkeypatch.setattr(get_settings(), "ingest_requests_per_minute", 2)
    first = make_source(logged, "first")["api_key"]
    second = make_source(logged, "second")["api_key"]
    assert [push(anon, first, [ev(i)]).status_code for i in range(1, 4)] == [200, 200, 429]
    assert push(anon, first, [ev(9)]).headers["retry-after"] == "60"
    assert push(anon, second, [ev(1)]).status_code == 200  # other keys unaffected


# ---------- accepting events ----------


def test_accepted_events_are_stored_as_live_with_the_source_name(logged, anon):
    key = make_source(logged, "company-idp")["api_key"]
    body = push(anon, key, [ev(1, occurred_at=stamp(hours=2), account="Somchai", reason="bad_password", path="/vpn")]).json()
    assert body["accepted"] == 1 and body["results"][0]["status"] == "accepted"
    with SessionLocal() as db:
        row = db.scalar(select(SecurityEvent).where(SecurityEvent.source_id.is_not(None)))
        assert row.source == "company-idp" and row.is_demo is False and row.user_id is None
        assert row.external_id == "evt-1" and row.severity == "medium"
        assert row.metadata_json == {"account": "somchai", "reason": "bad_password", "path": "/vpn"}
    listed = logged.get("/api/events?source=company-idp").json()
    assert listed["total"] == 1 and listed["items"][0]["source"] == "company-idp"
    assert logged.get("/api/events?source=other").json()["total"] == 0
    assert logged.get("/api/events?q=company-idp").json()["total"] == 1
    assert logged.get("/api/events?scope=demo").json()["total"] == 0


def test_timezone_offsets_are_converted_to_utc(logged, anon):
    key = make_source(logged)["api_key"]
    local = datetime.now(timezone(timedelta(hours=7))) - timedelta(hours=1)
    push(anon, key, [ev(1, occurred_at=local.isoformat())])
    with SessionLocal() as db:
        stored = db.scalar(select(SecurityEvent.occurred_at).where(SecurityEvent.source_id.is_not(None)))
    expected = local.astimezone(timezone.utc).replace(tzinfo=None, microsecond=0)
    assert abs(stored - expected) < timedelta(seconds=2)


def test_repeating_a_batch_is_safe(logged, anon):
    key = make_source(logged)["api_key"]
    batch = [ev(1), ev(2), ev(2)]  # the last one repeats an id inside the same batch
    first = push(anon, key, batch).json()
    assert (first["accepted"], first["duplicates"]) == (2, 1)
    again = push(anon, key, batch).json()
    assert (again["accepted"], again["duplicates"]) == (0, 3)
    assert count(SecurityEvent, SecurityEvent.source_id.is_not(None)) == 2


def test_same_external_id_is_allowed_from_different_sources(logged, anon):
    a = make_source(logged, "a")["api_key"]
    b = make_source(logged, "b")["api_key"]
    assert push(anon, a, [ev(1)]).json()["accepted"] == 1
    assert push(anon, b, [ev(1)]).json()["accepted"] == 1


def test_database_enforces_uniqueness_but_not_for_internal_events(logged):
    source = make_source(logged)
    with SessionLocal() as db:
        for _ in range(3):  # NULL source/external id never collide
            record_event(db, "login_success", "198.51.100.5")
        db.commit()
        record_event(db, "login_failed", "198.51.100.5", source="x", source_id=source["id"], external_id="same")
        db.commit()
        with pytest.raises(IntegrityError):
            record_event(db, "login_failed", "198.51.100.5", source="x", source_id=source["id"], external_id="same")


def test_a_lost_insert_race_is_reported_as_duplicate(logged, anon, monkeypatch):
    key = make_source(logged)["api_key"]
    import app.routers.ingest as module

    real, calls = module.record_event, {"n": 0}

    def flaky(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise IntegrityError("insert", {}, Exception("unique"))
        return real(*args, **kwargs)

    monkeypatch.setattr(module, "record_event", flaky)
    body = push(anon, key, [ev(1, occurred_at=stamp(minutes=5)), ev(2)]).json()
    assert [r["status"] for r in body["results"]] == ["duplicate", "accepted"]


# ---------- rejecting bad events without failing the batch ----------


@pytest.mark.parametrize(
    "bad,field",
    [
        ({"source_ip": "999.1.1.1"}, "source_ip"),
        ({"source_ip": "not-an-ip"}, "source_ip"),
        ({"event_type": "rule_changed"}, "event_type"),
        ({"event_type": "alert_updated"}, "event_type"),
        ({"event_type": "report_exported"}, "event_type"),
        ({"occurred_at": "2026-12-17T10:00:00"}, "occurred_at"),
        ({"occurred_at": 1760000000}, "occurred_at"),
        ({"occurred_at": "yesterday"}, "occurred_at"),
        ({"password": "hunter2"}, "password"),
        ({"account": "bad account!"}, "account"),
        ({"account": ""}, "account"),
        ({"reason": "line1\nline2"}, "reason"),
        ({"path": "x" * 201}, "path"),
        ({"external_id": "has space"}, "external_id"),
        ({"external_id": ""}, "external_id"),
        ({"external_id": "x" * 101}, "external_id"),
    ],
)
def test_one_bad_event_is_rejected_and_the_rest_are_kept(logged, anon, bad, field):
    key = make_source(logged)["api_key"]
    body = push(anon, key, [ev(1), ev(2, **bad), ev(3)]).json()
    assert [r["status"] for r in body["results"]] == ["accepted", "rejected", "accepted"]
    reason = body["results"][1]["reason"]
    assert field in reason
    for secret in ("999.1.1.1", "hunter2", "line1"):
        assert secret not in json.dumps(body)


def test_missing_required_fields_are_rejected(logged, anon):
    key = make_source(logged)["api_key"]
    body = push(anon, key, [{"event_type": "login_failed"}, "text", 5, None]).json()
    assert body["rejected"] == 4 and body["accepted"] == 0


def test_time_window(logged, anon):
    key = make_source(logged)["api_key"]
    events = [
        ev(1, occurred_at=stamp(days=8)),  # older than 7 days
        ev(2, occurred_at=stamp(days=6, hours=23)),  # inside
        ev(3, occurred_at=stamp(minutes=-10)),  # 10 minutes in the future
        ev(4, occurred_at=stamp(minutes=-2)),  # small clock skew is fine
    ]
    statuses = [r["status"] for r in push(anon, key, events).json()["results"]]
    assert statuses == ["rejected", "accepted", "rejected", "accepted"]


def test_request_shape_limits(logged, anon):
    key = make_source(logged)["api_key"]
    headers = {"Authorization": f"Bearer {key}"}
    assert push(anon, key, []).status_code == 422
    assert push(anon, key, [ev(i) for i in range(101)]).status_code == 422
    assert anon.post("/api/ingest/events", json={"events": "x"}, headers=headers).status_code == 422
    assert anon.post("/api/ingest/events", json={"events": [ev()], "extra": 1}, headers=headers).status_code == 422
    huge = b'{"events":[' + b'{"a":"' + b"x" * 120000 + b'"}]}'
    assert anon.post("/api/ingest/events", content=huge, headers={**headers, "Content-Type": "application/json"}).status_code == 413


def test_larger_body_is_allowed_only_on_the_ingest_path(logged, anon):
    key = make_source(logged)["api_key"]
    batch = [ev(i, reason="r" * 200) for i in range(50)]  # roughly 20 KB, above the 16 KiB default
    assert len(json.dumps({"events": batch})) > 16384
    assert push(anon, key, batch).json()["accepted"] == 50
    padded = {"username": "admin", "password": "x" * 20000}
    assert anon.post("/api/auth/login", json=padded, headers={"Origin": "http://testserver"}).status_code == 413


def test_only_the_configured_batch_size_applies(logged, anon, monkeypatch):
    monkeypatch.setattr(get_settings(), "ingest_max_batch", 3)
    key = make_source(logged)["api_key"]
    assert push(anon, key, [ev(i) for i in range(1, 4)]).status_code == 200
    assert push(anon, key, [ev(i) for i in range(4, 8)]).status_code == 422


def test_a_full_batch_is_processed_in_reasonable_time(logged, anon):
    key = make_source(logged)["api_key"]
    batch = [ev(i, source_ip=f"203.0.113.{i % 200 + 1}") for i in range(100)]
    started = time.perf_counter()
    assert push(anon, key, batch).json()["accepted"] == 100
    assert time.perf_counter() - started < 10


# ---------- detection ----------


def test_ingested_failures_raise_an_alert_with_the_events_as_evidence(logged, anon):
    key = make_source(logged)["api_key"]
    base = datetime.now(timezone.utc) - timedelta(minutes=2)
    # Sent newest-first on purpose: the server orders a batch by event time.
    events = [
        ev(i, source_ip="203.0.113.9", occurred_at=(base + timedelta(seconds=10 * i)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        for i in reversed(range(5))
    ]
    assert push(anon, key, events).json()["accepted"] == 5
    assert "AUTH-001" in rule_ids()
    alert = next(a for a in logged.get("/api/alerts").json()["items"] if a["rule_id"] == "AUTH-001")
    detail = logged.get(f"/api/alerts/{alert['id']}").json()
    assert alert["is_demo"] is False and alert["subject"] == "203.0.113.9"
    assert len(detail["events"]) == 5 and {e["source"] for e in detail["events"]} == {"company-idp"}
    assert count(Alert, Alert.is_demo.is_(True)) == 0


def test_ingested_events_do_not_leak_into_the_demo_scope(logged, anon):
    key = make_source(logged)["api_key"]
    push(anon, key, [ev(i, source_ip="203.0.113.9") for i in range(6)])
    assert logged.get("/api/overview?scope=demo").json()["total_events"] == 0
    assert logged.get("/api/overview?scope=live").json()["login_failed"] >= 6


def test_unusual_hour_login_from_a_source_raises_a_low_alert(logged, anon):
    key = make_source(logged)["api_key"]
    night = (datetime.now(timezone.utc) - timedelta(days=1)).replace(hour=19, minute=0, second=0, microsecond=0)  # 02:00 Bangkok
    body = push(anon, key, [ev(1, event_type="login_success", occurred_at=night.strftime("%Y-%m-%dT%H:%M:%SZ"), account="somchai")]).json()
    assert body["accepted"] == 1 and rule_ids() == ["AUTH-004"]
    with SessionLocal() as db:
        assert db.scalar(select(Alert.subject)) == "somchai"


def test_ingested_unauthorized_access_is_stored_but_cannot_trigger_access_001(logged, anon):
    # ACCESS-001 is about SENTINEL's own signed-in users; an outside source has no user_id.
    key = make_source(logged)["api_key"]
    assert push(anon, key, [ev(1, event_type="unauthorized_access", path="/admin")]).json()["accepted"] == 1
    assert rule_ids() == []


def test_known_limitation_events_arriving_after_a_later_one_are_not_re_evaluated(logged, anon):
    """Documented in docs/API.md: send events roughly in time order across requests."""
    key = make_source(logged)["api_key"]
    base = datetime.now(timezone.utc) - timedelta(minutes=3)
    at = lambda s: (base + timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%SZ")
    push(anon, key, [ev(i, source_ip="203.0.113.9", occurred_at=at(10 + i)) for i in range(1, 5)])
    assert rule_ids() == []  # four failures: below the threshold of five
    push(anon, key, [ev(9, source_ip="203.0.113.9", occurred_at=at(5))])  # the fifth, but older
    assert rule_ids() == []  # a late arrival does not complete the pattern retroactively


def test_demo_data_is_unaffected_by_the_new_columns(logged):
    assert logged.post("/api/demo/seed").status_code == 200
    items = logged.get("/api/events?scope=demo&page_size=100").json()["items"]
    assert items and all(i["source"] is None for i in items)


# ---------- secrets and CLI ----------


def test_the_key_never_appears_in_logs_events_or_exports(logged, anon, caplog):
    caplog.set_level("DEBUG")
    key = make_source(logged)["api_key"]
    push(anon, key, [ev(1)])
    push(anon, key[:-3] + "xxx", [ev(2)])
    csv = logged.post("/api/reports/export?format=csv").text
    assert ",Source" in csv  # the events table in the CSV has a Source column
    with SessionLocal() as db:
        dump = json.dumps([e.metadata_json for e in db.scalars(select(SecurityEvent))])
    assert key not in dump and key not in caplog.text and key not in csv


def test_cli_creates_and_revokes_sources(anon, capsys, monkeypatch):
    from app import cli

    monkeypatch.setattr(sys, "argv", ["cli", "create-ingest-source", "--name", "cli-source"])
    cli.main()
    key = capsys.readouterr().out.strip().splitlines()[-1]
    assert key.startswith("snt_")
    assert push(anon, key, [ev(1)]).json()["accepted"] == 1
    with pytest.raises(SystemExit):
        cli.main()  # same name again
    monkeypatch.setattr(sys, "argv", ["cli", "revoke-ingest-source", "--name", "cli-source"])
    cli.main()
    assert push(anon, key, [ev(2)]).status_code == 401
