"""Apply immutable, versioned SQL migrations in a single transaction."""
import hashlib
from pathlib import Path

from app.core.config import get_settings
from app.telemetry.storage import connect


def migrate(settings):
    with connect(settings) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(746812039)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version text PRIMARY KEY, checksum text NOT NULL,
                applied_at timestamptz NOT NULL DEFAULT now()
            )
        """)
        for file in sorted(Path(__file__).parent.glob("[0-9]*_*.sql")):
            sql = file.read_text(encoding="utf-8")
            data = sql.encode("utf-8")
            digest = hashlib.sha256(data).hexdigest()
            row = conn.execute(
                "SELECT checksum FROM schema_migrations WHERE version = %s", (file.name,)
            ).fetchone()
            if row:
                if row[0] != digest:
                    raise RuntimeError(f"Migration checksum changed: {file.name}")
                continue
            conn.execute(sql)
            conn.execute(
                "INSERT INTO schema_migrations (version, checksum) VALUES (%s, %s)",
                (file.name, digest),
            )


if __name__ == "__main__":
    migrate(get_settings())
    print("Database migrations applied.")
