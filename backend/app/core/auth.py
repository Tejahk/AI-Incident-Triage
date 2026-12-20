"""Fail closed when a credential is reused across roles or origins."""
import secrets


def collector_tokens(settings):
    return {"real": settings.telemetry_real_token.get_secret_value(),
            "simulated": settings.telemetry_simulated_token.get_secret_value()}


def operator_tokens(settings):
    return {"real": settings.ops_real_token.get_secret_value(),
            "simulated": settings.ops_simulated_token.get_secret_value()}


def equal(first, second):
    return secrets.compare_digest(first.encode(), second.encode())


def scope_for(request, configured, other_role):
    # Reject ambiguous headers and shared credentials, including cross-role reuse.
    headers = request.headers.getlist("authorization")
    if len(headers) != 1:
        return None
    scheme, _, token = headers[0].partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    for origin, value in configured.items():
        others = [v for k, v in configured.items() if k != origin] + list(other_role.values())
        if len(value) >= 32 and equal(token, value) and not any(other and equal(value, other) for other in others):
            return origin
    return None
