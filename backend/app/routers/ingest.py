"""Machine-to-machine event ingestion.

Authentication is an API key sent as `Authorization: Bearer <key>`. This router never
reads the session cookie, so it needs (and has) no CSRF token; the Origin check in
`main.boundary` is skipped only for this exact path and only when a Bearer header is
present. Every other mutating endpoint keeps the Origin + CSRF requirements.
"""

from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from ..config import get_settings
from ..database import get_db
from ..dependencies import source_ip
from ..models import IngestSource, SecurityEvent, utcnow
from ..schemas import IngestBatch, IngestEvent
from ..security import rate_hit
from ..services.events import record_event
from ..services.ingest import find_by_key

router = APIRouter(prefix="/api/ingest", tags=["Ingestion"])

FUTURE_SKEW = timedelta(minutes=5)
TOUCH_SECONDS = 60


def bearer_token(request: Request):
    header = request.headers.get("authorization", "")
    return header[7:].strip() if header[:7].lower() == "bearer " else ""


def ingest_source(request: Request, db=Depends(get_db)):
    cfg = get_settings()
    ip = source_ip(request)
    source = find_by_key(db, bearer_token(request))
    if source is None or source.revoked_at is not None:
        # Same answer for unknown, malformed and revoked keys. Failed attempts are
        # throttled per address and audited at the same low rate as other denials.
        if not rate_hit(db, "ingest-fail", ip, 30, 60):
            db.commit()
            raise HTTPException(
                429, "Request limit exceeded", headers={"Retry-After": "60"}
            )
        if rate_hit(db, "ingest-audit", ip, 5, 60):
            record_event(
                db,
                "unauthorized_access",
                ip,
                metadata={"path": request.url.path, "reason": "invalid_ingest_key"},
            )
        db.commit()
        raise HTTPException(
            401, "Invalid or missing API key", headers={"WWW-Authenticate": "Bearer"}
        )
    if not rate_hit(
        db, "ingest", str(source.id), cfg.ingest_requests_per_minute, 60
    ):
        db.commit()
        raise HTTPException(
            429, "Request limit exceeded", headers={"Retry-After": "60"}
        )
    now = utcnow()
    cutoff = now - timedelta(seconds=TOUCH_SECONDS)
    db.execute(
        update(IngestSource)
        .where(
            IngestSource.id == source.id,
            (IngestSource.last_used_at.is_(None))
            | (IngestSource.last_used_at <= cutoff),
        )
        .values(last_used_at=now)
    )
    db.commit()
    return source


def reject(index, reason):
    return {"index": index, "status": "rejected", "reason": reason}


@router.post("/events")
def ingest_events(
    payload: IngestBatch, source=Depends(ingest_source), db=Depends(get_db)
):
    cfg = get_settings()
    if len(payload.events) > cfg.ingest_max_batch:
        raise HTTPException(
            422, f"Batch too large; send at most {cfg.ingest_max_batch} events"
        )
    now = utcnow()
    oldest = now - timedelta(days=cfg.ingest_max_age_days)
    results = [None] * len(payload.events)
    valid = []
    for index, raw in enumerate(payload.events):
        try:
            event = IngestEvent.model_validate(raw)
        except ValidationError as exc:
            # Report field names only, never the submitted values.
            fields = sorted({".".join(str(p) for p in e["loc"]) or "event" for e in exc.errors()})
            results[index] = reject(index, ("invalid_fields: " + ",".join(fields))[:200])
            continue
        if not oldest <= event.occurred_utc <= now + FUTURE_SKEW:
            results[index] = reject(index, "occurred_at_out_of_range")
            continue
        valid.append((index, event))

    seen = set()
    if valid:
        seen = set(
            db.scalars(
                select(SecurityEvent.external_id).where(
                    SecurityEvent.source_id == source.id,
                    SecurityEvent.external_id.in_({e.external_id for _, e in valid}),
                )
            )
        )
    # Oldest first, so time-window rules see a batch in the order it happened.
    valid.sort(key=lambda pair: (pair[1].occurred_utc, pair[0]))
    for index, event in valid:
        duplicate = {
            "index": index,
            "status": "duplicate",
            "external_id": event.external_id,
        }
        if event.external_id in seen:
            results[index] = duplicate
            continue
        seen.add(event.external_id)
        metadata = {
            k: v
            for k, v in {
                "account": event.account,
                "reason": event.reason,
                "path": event.path,
            }.items()
            if v is not None
        }
        try:
            with db.begin_nested():
                saved = record_event(
                    db,
                    event.event_type,
                    event.source_ip,
                    None,
                    metadata,
                    occurred_at=event.occurred_utc,
                    source=source.name,
                    source_id=source.id,
                    external_id=event.external_id,
                )
        except IntegrityError:
            # Another request stored this external_id between our check and insert.
            results[index] = duplicate
            continue
        results[index] = {
            "index": index,
            "status": "accepted",
            "external_id": event.external_id,
            "event_id": saved.id,
        }
    db.commit()
    count = lambda name: sum(1 for r in results if r["status"] == name)
    return {
        "accepted": count("accepted"),
        "duplicates": count("duplicate"),
        "rejected": count("rejected"),
        "results": results,
    }
