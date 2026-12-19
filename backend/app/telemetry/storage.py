import hashlib
import json

import psycopg
from psycopg.types.json import Jsonb

from app.core.config import Settings
from app.telemetry.models import Batch


class EventConflict(Exception):
    pass


def connect(settings: Settings):
    return psycopg.connect(
        host=settings.db_host, port=settings.db_port, dbname=settings.db_name,
        user=settings.db_user, password=settings.db_password.get_secret_value(),
        connect_timeout=3, options="-c statement_timeout=5000 -c lock_timeout=3000",
    )


def store_batch(settings: Settings, origin: str, batch: Batch) -> tuple[int, int]:
    inserted = 0
    with connect(settings) as conn:
        # Consistent lock order for concurrent batches with overlapping IDs.
        for event in sorted(batch.events, key=lambda e: (e.source, str(e.event_id))):
            payload = event.model_dump(mode="json")
            digest = hashlib.sha256(
                json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode()
            ).hexdigest()
            row = conn.execute("""
                INSERT INTO telemetry_events
                    (origin, source, event_id, kind, observed_at, payload, fingerprint)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (origin, source, event_id) DO NOTHING
                RETURNING id
            """, (origin, event.source, event.event_id, event.kind, event.timestamp,
                  Jsonb(payload), digest)).fetchone()
            if row:
                inserted += 1
            else:
                existing = conn.execute("""
                    SELECT fingerprint FROM telemetry_events
                    WHERE origin = %s AND source = %s AND event_id = %s
                """, (origin, event.source, event.event_id)).fetchone()
                if not existing or existing[0] != digest:
                    raise EventConflict
    return inserted, len(batch.events) - inserted
