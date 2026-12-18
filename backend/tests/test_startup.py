from fastapi.testclient import TestClient
from sqlalchemy import delete, select, func

from app.database import SessionLocal
from app.main import app
from app.models import DetectionRule


def rule_count():
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(DetectionRule))


def test_startup_installs_default_rules_on_empty_database():
    with SessionLocal() as db:
        db.execute(delete(DetectionRule))
        db.commit()
    assert rule_count() == 0
    with TestClient(app):
        pass
    assert rule_count() == 5


def test_startup_keeps_existing_rule_settings():
    with SessionLocal() as db:
        rule = db.get(DetectionRule, "AUTH-001")
        rule.enabled = False
        rule.threshold = 9
        db.commit()
    with TestClient(app):
        pass
    with SessionLocal() as db:
        rule = db.get(DetectionRule, "AUTH-001")
        assert rule.enabled is False
        assert rule.threshold == 9
