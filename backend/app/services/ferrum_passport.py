"""Passport forwarded to Ferrum and the execution gate.

The bearer is the caller's broker passport, from the Authorization header or
the session cookie. A static ``FERRUM_BEARER_TOKEN`` is used only where BRA runs
without sign-in (local development): with sign-in on, a request without a passport
is a stranger's, and must not reach Ferrum with the operator's rights.
"""

from __future__ import annotations

from fastapi import Request

from app.core.config import get_settings


def passport_from_request(request: Request) -> str | None:
    """Return the caller's passport, or None when the request has none."""
    header = request.headers.get("authorization") or ""
    if header.lower().startswith("bearer "):
        token = header.split(" ", 1)[1].strip()
        if token.count(".") >= 2:
            return token
    cookie_name = get_settings().session_cookie_name
    cookie = (request.cookies.get(cookie_name) or "").strip()
    if cookie.count(".") >= 2:
        return cookie
    return None


def ferrum_bearer(request: Request | None = None) -> str | None:
    """Caller passport; without sign-in the static operator token; else None."""
    if request is not None:
        token = passport_from_request(request)
        if token:
            return token
        if get_settings().auth_enabled:
            return None
    static = (get_settings().ferrum_bearer_token or "").strip()
    return static or None
