"""Deprecated DRS paths (same schedule and headers as Ferrum ADR-042).

The old ``/ga4gh/drs/v1`` places of BRA-only DRS endpoints answer for one more release
with ``Deprecation`` (RFC 9745), ``Sunset`` (RFC 8594) and ``Link: rel="successor-version"``.
"""

from __future__ import annotations

import re

# Same dates as Ferrum's aliases.
DEPRECATION = "@1797292800"
SUNSET = "Fri, 15 Jan 2027 00:00:00 GMT"

_OLD = "/ga4gh/drs/v1"
_NEW = "/api/v1/drs"
_STREAM = re.compile(r"^/ga4gh/drs/v1/objects/(.+)/stream$")


def successor(method: str, path: str) -> str | None:
    """New path for a deprecated DRS request, or None when the path is not deprecated."""
    if path == f"{_OLD}/objects" and method in ("GET", "POST"):
        return f"{_NEW}/objects" if method == "GET" else f"{_NEW}/ingest/file"
    if path == f"{_OLD}/objects/extract-metadata" and method == "POST":
        return f"{_NEW}/objects/extract-metadata"
    m = _STREAM.match(path)
    if m and method in ("GET", "HEAD"):
        return f"{_NEW}/objects/{m.group(1)}/stream"
    return None


def deprecation_headers(method: str, path: str) -> dict[str, str]:
    new = successor(method, path)
    if new is None:
        return {}
    return {
        "Deprecation": DEPRECATION,
        "Sunset": SUNSET,
        "Link": f'<{new}>; rel="successor-version"',
    }
