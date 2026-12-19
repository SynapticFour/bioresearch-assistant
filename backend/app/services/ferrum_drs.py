"""Client for Ferrum's DRS, BRA's only DRS.

BRA stores no objects of its own. Its DRS routes are proxied to Ferrum
(``ferrum_backend.maybe_proxy_ferrum``), and BRA code that needs an object (PhenoFlow,
phenopacket asset links, the FAIR export) reads it here, as the caller: the caller's
token is forwarded, so Ferrum's owner isolation applies.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import get_settings
from app.services import ferrum_backend

logger = logging.getLogger(__name__)

DRS_PREFIX = "/ga4gh/drs/v1"
DRS_API_PREFIX = "/api/v1/drs"

NOT_CONFIGURED = ferrum_backend.DRS_NOT_CONFIGURED


class FerrumDrsError(RuntimeError):
    """Ferrum DRS is not configured, not reachable, or refused the request."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class DrsBase:
    spec: str  # .../ga4gh/drs/v1
    api: str  # .../api/v1/drs
    follow_redirects: bool


async def _base() -> DrsBase:
    settings = get_settings()
    base, from_registry = await ferrum_backend._resolve_base(  # noqa: SLF001
        settings, artifact="drsservice", static_url=settings.ferrum_drs_url
    )
    if not base:
        raise FerrumDrsError(NOT_CONFIGURED, status_code=503)
    origin = ferrum_backend.drs_origin(base)
    return DrsBase(
        spec=origin + DRS_PREFIX,
        api=origin + DRS_API_PREFIX,
        follow_redirects=not from_registry,
    )


def _headers(bearer: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {bearer}"} if bearer else {}


def _client(base: DrsBase, timeout: float = 30.0) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout),
        follow_redirects=base.follow_redirects,
        transport=ferrum_backend._transport,  # noqa: SLF001
    )


def _raise_for(resp: httpx.Response, what: str) -> None:
    if resp.status_code < 400:
        return
    try:
        detail = resp.json()
        msg = detail.get("msg") or detail.get("detail") or detail.get("message") or resp.text
    except ValueError:
        msg = resp.text
    raise FerrumDrsError(
        f"Ferrum DRS {what}: HTTP {resp.status_code}: {msg}"[:500],
        status_code=resp.status_code if resp.status_code in (400, 401, 403) else 502,
    )


def _object_path(object_id: str) -> str:
    return quote(object_id, safe="")


async def get_object(*, bearer: str | None, object_id: str) -> dict[str, Any] | None:
    """GET /objects/{id}: the DRS object, or None when Ferrum does not have it (404)."""
    base = await _base()
    async with _client(base) as client:
        try:
            resp = await client.get(
                f"{base.spec}/objects/{_object_path(object_id)}", headers=_headers(bearer)
            )
        except httpx.RequestError as exc:
            raise FerrumDrsError(f"Ferrum DRS not reachable at {base.spec}: {exc}") from exc
    if resp.status_code == 404:
        return None
    _raise_for(resp, f"GET /objects/{object_id}")
    return resp.json()


async def get_access_url(*, bearer: str | None, object_id: str) -> str | None:
    """A URL that returns the object's bytes, or None when the object is not there.

    Takes the first access method with an ``access_url``; otherwise resolves the first
    ``access_id`` through ``GET /objects/{id}/access/{access_id}``.
    """
    obj = await get_object(bearer=bearer, object_id=object_id)
    if obj is None:
        return None
    methods = [m for m in obj.get("access_methods") or [] if isinstance(m, dict)]
    for method in methods:
        url = (method.get("access_url") or {}).get("url")
        if url:
            return str(url)
    for method in methods:
        access_id = method.get("access_id")
        if not access_id:
            continue
        access_path = f"{_object_path(object_id)}/access/{quote(str(access_id), safe='')}"
        base = await _base()
        async with _client(base) as client:
            try:
                resp = await client.get(
                    f"{base.spec}/objects/{access_path}",
                    headers=_headers(bearer),
                )
            except httpx.RequestError as exc:
                raise FerrumDrsError(f"Ferrum DRS not reachable at {base.spec}: {exc}") from exc
        if resp.status_code == 404:
            continue
        _raise_for(resp, f"access {access_id} of {object_id}")
        url = resp.json().get("url")
        if url:
            return str(url)
    return None


async def list_objects(*, bearer: str | None, limit: int = 500) -> list[dict[str, Any]]:
    """GET /api/v1/drs/objects: the objects the caller may see (Ferrum catalog)."""
    base = await _base()
    async with _client(base) as client:
        try:
            resp = await client.get(
                f"{base.api}/objects", params={"limit": limit}, headers=_headers(bearer)
            )
        except httpx.RequestError as exc:
            raise FerrumDrsError(f"Ferrum DRS not reachable at {base.api}: {exc}") from exc
    _raise_for(resp, "GET /api/v1/drs/objects")
    body = resp.json()
    if isinstance(body, dict):
        items = body.get("objects") or body.get("items") or []
    else:
        items = body
    return [item for item in items if isinstance(item, dict)]
