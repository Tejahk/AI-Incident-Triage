"""Persistent, fail-closed reservation; never refund a provider attempt."""
from contextlib import asynccontextmanager

import psycopg


class PostgresQuota:
    def __init__(self, dsn, *, secure=True):
        self.dsn = dsn
        # secure=False is only injected by disposable PostgreSQL tests.
        self.options = ({"sslmode": "verify-full", "sslrootcert": "system",
                         "channel_binding": "require"} if secure else {"sslmode": "disable"})

    @asynccontextmanager
    async def admit(self):
        # Direct, not transaction-pooled connection: session lock spans inference.
        async with await psycopg.AsyncConnection.connect(
            self.dsn, autocommit=True, connect_timeout=5,
            options="-c statement_timeout=2500 -c lock_timeout=1000", **self.options,
        ) as conn:
            cursor = await conn.execute("SELECT pg_try_advisory_lock(746812072)")
            if not (await cursor.fetchone())[0]:
                yield "busy"
                return
            cursor = await conn.execute("SELECT demo_quota.reserve()")
            code = (await cursor.fetchone())[0]
            # Autocommit makes the rolling quota durable before sending anything.
            yield code
            # Closing the connection releases the session lock even on failure.
