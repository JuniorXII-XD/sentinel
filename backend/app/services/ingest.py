"""Ingestion sources: creating, revoking and authenticating API keys."""

import secrets
from sqlalchemy import select
from ..models import IngestSource, utcnow
from ..security import digest

KEY_PREFIX = "snt_"
MAX_ACTIVE_SOURCES = 50


def create_source(db, name, created_by=None):
    """Return (source, plaintext_key). The key is shown once and only its hash is stored."""
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    source = IngestSource(
        name=name, key_prefix=key[:12], key_hash=digest(key), created_by=created_by
    )
    db.add(source)
    db.flush()
    return source, key


def revoke_source(db, source):
    if source.revoked_at is None:
        source.revoked_at = utcnow()
    return source


def find_by_key(db, key):
    if not key or len(key) > 128:
        return None
    return db.scalar(select(IngestSource).where(IngestSource.key_hash == digest(key)))
