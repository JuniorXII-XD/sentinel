import re
from datetime import timezone
from typing import Any, Literal
from ipaddress import ip_address, ip_network
from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    ConfigDict,
    field_validator,
)

Role = Literal["admin", "analyst"]
Severity = Literal["low", "medium", "high", "critical"]
Status = Literal["open", "investigating", "resolved"]
Scope = Literal["live", "demo"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(StrictModel):
    username: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=1, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize(cls, value):
        return value.lower()


class NewUser(Login):
    password: str = Field(min_length=12, max_length=128)
    role: Role = "analyst"


class UserChange(StrictModel):
    role: Role
    is_active: bool


class AlertChange(StrictModel):
    status: Status
    note: str = Field(min_length=1, max_length=2000)
    expected_updated_at: str

    @field_validator("note")
    @classmethod
    def meaningful(cls, value):
        if not value.strip():
            raise ValueError("A note is required")
        return value.strip()


class RuleChange(StrictModel):
    enabled: bool


class DemoEvent(StrictModel):
    source_ip: str
    event_type: Literal["login_failed", "login_success"]
    account: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_.-]+$")

    @field_validator("source_ip")
    @classmethod
    def documentation_ip(cls, value):
        address = ip_address(value)
        if not any(
            address in ip_network(x)
            for x in ["192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"]
        ):
            raise ValueError("Documentation IP range required")
        return str(address)


# --- Log ingestion -------------------------------------------------------------
# Only event types that are meaningful from an outside system. SENTINEL's own audit
# types (rule_changed, alert_updated, report_exported, demo_seeded) are excluded so a
# source cannot forge SENTINEL's audit trail.
INGEST_EVENT_TYPES = (
    "login_failed",
    "login_success",
    "logout",
    "unauthorized_access",
    "privilege_changed",
    "suspicious_activity",
)
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


class IngestBatch(StrictModel):
    # Items stay raw dicts so one malformed event is rejected on its own instead of
    # failing the whole request. The size limit is enforced in the router.
    events: list[Any] = Field(min_length=1)


class IngestEvent(StrictModel):
    external_id: str = Field(pattern=r"^[\x21-\x7e]{1,100}$")
    event_type: Literal[INGEST_EVENT_TYPES]
    source_ip: str = Field(max_length=45)
    occurred_at: AwareDatetime
    account: str | None = Field(
        default=None, min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_.@+-]+$"
    )
    reason: str | None = Field(default=None, max_length=200)
    path: str | None = Field(default=None, max_length=200)

    @field_validator("occurred_at", mode="before")
    @classmethod
    def text_timestamp_only(cls, value):
        if not isinstance(value, str):
            raise ValueError("ISO 8601 text with a time zone is required")
        return value

    @field_validator("source_ip")
    @classmethod
    def valid_ip(cls, value):
        return str(ip_address(value))

    @field_validator("account")
    @classmethod
    def lower_account(cls, value):
        return value.lower() if value else value

    @field_validator("reason", "path")
    @classmethod
    def printable(cls, value):
        if value is not None and _CONTROL.search(value):
            raise ValueError("Control characters are not allowed")
        return value

    @property
    def occurred_utc(self):
        return self.occurred_at.astimezone(timezone.utc).replace(tzinfo=None)


class NewIngestSource(StrictModel):
    name: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9][A-Za-z0-9 _.-]*$")

    @field_validator("name")
    @classmethod
    def trimmed(cls, value):
        return value.strip()
