import re
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:/-]*$")]
AttributeValue = Annotated[str, StringConstraints(max_length=512)]
HexTraceId = Annotated[str, StringConstraints(to_lower=True, pattern=r"^[0-9a-fA-F]{32}$")]
HexSpanId = Annotated[str, StringConstraints(to_lower=True, pattern=r"^[0-9a-fA-F]{16}$")]


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    event_id: UUID
    timestamp: datetime
    source: Name
    attributes: dict[Name, AttributeValue] = Field(default_factory=dict, max_length=24)

    @field_validator("attributes")
    @classmethod
    def safe_attributes(cls, value):
        if any("\x00" in item for item in value.values()):
            raise ValueError("NUL character not allowed")
        return value

    @field_validator("timestamp", mode="before")
    @classmethod
    def timestamp_string(cls, value):
        if not isinstance(value, str) or not re.match(r"^\d{4}-\d{2}-\d{2}T", value):
            raise ValueError("Timestamp must be an ISO 8601 string with offset")
        return value

    @field_validator("timestamp")
    @classmethod
    def utc(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timezone required")
        return value.astimezone(timezone.utc)


class Log(Event):
    kind: Literal["log"]
    severity: Literal["DEBUG", "INFO", "WARN", "ERROR", "FATAL"]
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]

    @field_validator("message")
    @classmethod
    def safe_message(cls, value):
        if "\x00" in value:
            raise ValueError("NUL character not allowed")
        return value

    @field_validator("severity", mode="before")
    @classmethod
    def normalize_severity(cls, value):
        if isinstance(value, str):
            value = value.strip().upper()
            return {"WARNING": "WARN", "CRITICAL": "FATAL"}.get(value, value)
        return value


class Metric(Event):
    kind: Literal["metric"]
    name: Name
    unit: Name
    value: float = Field(strict=True)


class Trace(Event):
    kind: Literal["trace"]
    trace_id: HexTraceId
    span_id: HexSpanId
    operation: Name
    duration_ms: float = Field(strict=True, ge=0, le=86400000)
    status: Literal["ok", "error"]

    @field_validator("trace_id", "span_id")
    @classmethod
    def nonzero_id(cls, value):
        if not int(value, 16):
            raise ValueError("ID cannot be all zeros")
        return value


TelemetryEvent = Annotated[Log | Metric | Trace, Field(discriminator="kind")]


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[TelemetryEvent] = Field(min_length=1, max_length=100)
