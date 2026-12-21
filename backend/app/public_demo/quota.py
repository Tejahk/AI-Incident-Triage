"""Persistent, fail-closed reservation; never refund a provider attempt."""
import asyncio
from contextlib import asynccontextmanager

import psycopg

from app.public_demo.diagnostics import Progress

SESSION_LOCK = 746812072
STARTUP_OPTIONS = "-c statement_timeout=2500 -c lock_timeout=1000"


class PostgresQuota:
    def __init__(self, dsn, *, secure=True):
        self.dsn = dsn
        # secure=False is only injected by disposable PostgreSQL tests.
        self.options = ({"sslmode": "verify-full", "sslrootcert": "system",
                         "channel_binding": "require"} if secure else {"sslmode": "disable"})

    async def _connect(self, *, startup=True):
        return await psycopg.AsyncConnection.connect(
            self.dsn, autocommit=True, connect_timeout=5,
            options=STARTUP_OPTIONS if startup else "", **self.options,
        )

    @asynccontextmanager
    async def _session(self, *, startup=True):
        conn = await self._connect(startup=startup)
        try:
            yield conn
        finally:
            # Autocommit admits durably; close also rolls back the read-only
            # probe transaction and releases any session lock. Avoid psycopg's
            # context-manager rollback warning, which can include raw errors.
            await conn.close()

    @asynccontextmanager
    async def admit(self, progress=None):
        progress = progress or Progress()
        # Direct, not transaction-pooled connection: session lock spans inference.
        progress.stage = "db_connect"
        async with self._session() as conn:
            progress.stage = "advisory_lock"
            cursor = await conn.execute("SELECT pg_try_advisory_lock(%s)", (SESSION_LOCK,))
            if not (await cursor.fetchone())[0]:
                yield "busy"
                progress.stage = "db_close"
                return
            progress.stage = "quota_reservation"
            cursor = await conn.execute("SELECT demo_quota.reserve()")
            code = (await cursor.fetchone())[0]
            # Autocommit makes the rolling quota durable before sending anything.
            yield code
            progress.stage = "db_close"
            # Closing the connection releases the session lock even on failure.

    async def probe(self):
        """One bounded session, no reservation or provider. Compare only a named startup failure."""
        # Detect a Neon pooled hostname in the *actual* configured DSN without
        # emitting the host or attempting any connection to a different target.
        progress = Progress(mode="probe", stage="dsn_configuration")
        try:
            host = psycopg.conninfo.conninfo_to_dict(self.dsn).get("host", "")
            progress.report("pooler_hostname_detected" if "-pooler." in host.lower() else "ok")
        except Exception as exc:
            progress.failed(exc)
            return
        failure = await self._probe(startup=True)
        if failure == "startup_option":
            # Diagnostic comparison only, never an alternative admission path.
            await self._probe(startup=False)

    async def _probe(self, *, startup):
        progress = Progress(mode="probe" if startup else "probe_without_startup_options", stage="db_connect")
        try:
            async with asyncio.timeout(10):
                async with self._session(startup=startup) as conn:
                    progress.report()
                    if self.options.get("sslmode") == "verify-full":
                        progress.stage = "tls_session"
                        if not conn.pgconn.ssl_in_use:
                            progress.report("tls_not_active")
                            return
                        progress.report()
                    # No ledger reads/writes, no SECURITY DEFINER invocation.
                    # READ ONLY is an additional guard for all probe queries.
                    progress.stage = "read_only_transaction"
                    await conn.execute("BEGIN READ ONLY")
                    progress.report()
                    if not startup:
                        progress.stage = "session_setup"
                        await conn.execute("SET LOCAL statement_timeout = 2500")
                        await conn.execute("SET LOCAL lock_timeout = 1000")
                        progress.report()
                    progress.stage = "session_timeouts"
                    cursor = await conn.execute("SELECT count(*) = 2 FROM pg_settings WHERE "
                                                "(name = 'statement_timeout' AND setting = '2500') OR "
                                                "(name = 'lock_timeout' AND setting = '1000')")
                    if not (await cursor.fetchone())[0]:
                        progress.report("unexpected_session_timeouts")
                        return
                    progress.report()
                    progress.stage = "quota_permissions"
                    cursor = await conn.execute("SELECT has_schema_privilege(current_user, to_regnamespace('demo_quota'), 'USAGE'), "
                                                "has_function_privilege(current_user, to_regprocedure('demo_quota.reserve()'), 'EXECUTE')")
                    schema, function = await cursor.fetchone()
                    if schema is None or function is None:
                        progress.report("schema_or_function_missing")
                        return
                    if not schema or not function:
                        progress.report("permission_denied")
                        return
                    progress.report()
                    progress.stage = "ledger_privileges"
                    cursor = await conn.execute("SELECT has_table_privilege(current_user, "
                                                "to_regclass('demo_quota.admissions'), "
                                                "'SELECT,INSERT,UPDATE,DELETE,TRUNCATE'), "
                                                "has_schema_privilege(current_user, to_regnamespace('demo_quota'), 'CREATE')")
                    ledger_access, schema_create = await cursor.fetchone()
                    if ledger_access is None:
                        progress.report("ledger_missing")
                        return
                    if ledger_access or schema_create:
                        progress.report("excessive_privileges")
                        return
                    progress.report()
                    progress.stage = "advisory_lock"
                    cursor = await conn.execute("SELECT pg_try_advisory_lock(%s)", (SESSION_LOCK,))
                    if not (await cursor.fetchone())[0]:
                        progress.report("busy")
                        return
                    progress.report()
                    # Release immediately; connection close also releases it.
                    progress.stage = "advisory_unlock"
                    cursor = await conn.execute("SELECT pg_advisory_unlock(%s)", (SESSION_LOCK,))
                    if not (await cursor.fetchone())[0]:
                        progress.report("lock_not_held")
                        return
                    progress.report()
                    progress.stage = "db_close"
            progress.stage = "complete"
            progress.report()
        except Exception as exc:
            category = progress.failed(exc)
            return category if progress.stage == "db_connect" else None
