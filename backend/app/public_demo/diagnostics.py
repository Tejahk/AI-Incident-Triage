"""Fixed-vocabulary diagnostics. Never log exception text or connection values."""
import logging
import re
from dataclasses import dataclass

import psycopg

LOG = logging.getLogger("uvicorn.error")

# libpq connection errors often have no SQLSTATE. Match internally only, and
# emit a fixed category, never the message (which can contain credentials).
_CONNECT_ERRORS = (
    ("startup_option", ("unsupported startup parameter", "unrecognized configuration parameter",
                        "invalid command-line argument", "invalid value for parameter")),
    ("channel_binding", ("channel binding",)),
    ("tls_verification", ("certificate verify failed", "certificate verification", "root certificate", "certificate verify",
                          "certificate does not match", "server certificate")),
    ("tls_handshake", ("ssl error", "ssl connection", "tls handshake", "server does not support ssl")),
    ("connection_timeout", ("timeout expired", "connection timeout", "timed out")),
    ("authentication", ("authentication failed", "password authentication", "no password supplied")),
    ("endpoint_selection", ("endpoint id", "endpoint is not specified")),
    ("name_resolution", ("failed to resolve host", "could not translate host name", "name or service not known", "temporary failure in name resolution")),
    ("connection_refused", ("connection refused",)),
    ("invalid_connection_config", ("invalid connection option", "invalid dsn", "invalid uri", "missing \"=\"")),
)
_SQLSTATES = {
    "42501": "permission_denied", "42883": "function_missing", "3F000": "schema_missing",
    "55P03": "lock_timeout", "57014": "statement_cancelled", "53300": "connection_limit",
    "57P03": "database_starting", "28P01": "authentication", "28000": "authentication",
    "3D000": "database_missing", "25006": "read_only_violation", "22023": "invalid_parameter",
}


def classify(exc, stage):
    if isinstance(exc, TimeoutError):
        return "deadline_exceeded", "none"
    if isinstance(exc, psycopg.Error):
        state = exc.sqlstate
        # SQLSTATE is a protocol code, not a free-form diagnostic field.
        state = state if isinstance(state, str) and re.fullmatch(r"[0-9A-Z]{5}", state) else "none"
        if state == "22023" and stage == "db_connect":
            return "startup_option", state
        if state in _SQLSTATES:
            return _SQLSTATES[state], state
        if stage in {"db_connect", "dsn_configuration"}:
            message = str(exc).lower()
            for category, patterns in _CONNECT_ERRORS:
                if any(pattern in message for pattern in patterns):
                    return category, state
            if isinstance(exc, psycopg.ProgrammingError):
                return "invalid_connection_config", state
        return "database_error", state
    if isinstance(exc, (ValueError, TypeError, KeyError)):
        return "invalid_input_or_configuration", "none"
    return "unexpected_error", "none"


@dataclass
class Progress:
    mode: str = "request"
    stage: str = "evidence_preparation"

    def report(self, category="ok", sqlstate="none"):
        level = logging.INFO if category == "ok" else logging.WARNING
        LOG.log(level, "public_demo mode=%s stage=%s category=%s sqlstate=%s",
                self.mode, self.stage, category, sqlstate)

    def failed(self, exc):
        category, state = classify(exc, self.stage)
        self.report(category, state)
        return category


_PROVIDER_FAILURES = frozenset({
    "provider_disabled_or_origin_denied", "provider_disabled", "missing_api_key",
    "invalid_model", "provider_quota_exhausted", "provider_http_error",
    "response_too_large", "provider_timeout", "provider_transport",
    "invalid_response", "incomplete_or_refused", "invalid_model_metadata",
    "invalid_structured_output",
})

def provider_failed(scenario, category, http_status, attempts):
    """Log only allowlisted labels and a bounded HTTP status from the adapter."""
    scenario = scenario if isinstance(scenario, str) and scenario in {"db_timeout", "memory_pressure", "service_cascade"} else "unknown"
    category = category if isinstance(category, str) and category in _PROVIDER_FAILURES else "unknown_provider_failure"
    status = http_status if type(http_status) is int and 100 <= http_status <= 599 else "none"
    attempt = attempts if type(attempts) is int and attempts in (0, 1) else "unknown"
    LOG.warning("public_demo mode=request stage=provider_result scenario=%s category=%s provider_http_status=%s attempts=%s",
                scenario, category, status, attempt)
