"""Ferrum DRS/WES proxy (GA4GH HTTP).

BRA has no DRS or WES of its own: Ferrum is both. ``/ga4gh/drs/v1``, ``/api/v1/drs``
and ``/ga4gh/wes/v1`` traffic goes to the Ferrum named by ``FERRUM_DRS_URL`` /
``FERRUM_WES_URL`` (or found in the service registry). DRS paths follow Ferrum's layout
(ADR-042): spec paths to ``/ga4gh/drs/v1``, Ferrum-only ones (catalog, stream, ingest)
to ``/api/v1/drs``. Request and response bodies are streamed. Without a Ferrum DRS,
DRS requests answer 503 with what to set. BRA serves only the two endpoints Ferrum has
no equivalent for (``_BRA_ONLY_DRS``).
"""

from __future__ import annotations

import logging
import re
import socket
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import unquote

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from app.core.config import Settings, get_settings
from app.services.ferrum_passport import ferrum_bearer, passport_from_request
from app.services.service_registry import RegistryLookupError, lookup_service_url

logger = logging.getLogger(__name__)

_DRS_PREFIX = "/ga4gh/drs/v1"
_DRS_API_PREFIX = "/api/v1/drs"
_WES_PREFIX = "/ga4gh/wes/v1"

# Ferrum ADR-042: Ferrum-only DRS endpoints are under /api/v1/drs; the /ga4gh/drs/v1 forms
# were deprecated aliases until Ferrum G7 removed them.
_DRS_FERRUM_ONLY_SUFFIXES = ("stream", "view", "contents", "provenance")
# Tests replace this with an httpx.MockTransport.
_transport: httpx.AsyncBaseTransport | None = None

# Served by BRA itself, never proxied (Ferrum has no such endpoint).
_BRA_ONLY_DRS = ("/objects/extract-metadata", "/ingest/path")

DRS_NOT_CONFIGURED = (
    "BRA's DRS is Ferrum. Set FERRUM_DRS_URL (Ferrum base including /ga4gh/drs/v1) "
    "or a service registry (SERVICE_REGISTRY_URL)."
)

_HOP_BY_HOP = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
    "host",
    "content-length",
    "content-encoding",
}


def drs_origin(base: str) -> str:
    """Ferrum origin from a DRS base URL that ends in /ga4gh/drs/v1."""
    base = base.rstrip("/")
    return base[: -len(_DRS_PREFIX)] if base.endswith(_DRS_PREFIX) else base


def drs_upstream_url(base: str, path: str, query: str) -> str:
    """Ferrum URL for a BRA DRS request: spec paths stay, Ferrum-only ones go to /api/v1/drs."""
    origin = drs_origin(base)
    if path.startswith(_DRS_API_PREFIX):
        target = origin + path
    else:
        rest = path[len(_DRS_PREFIX) :].strip("/")
        parts = rest.split("/")
        ferrum_only = (
            parts[0] == "ingest"
            or parts == ["objects"]
            or (
                len(parts) >= 3 and parts[0] == "objects" and parts[-1] in _DRS_FERRUM_ONLY_SUFFIXES
            )
        )
        prefix = _DRS_API_PREFIX if ferrum_only else _DRS_PREFIX
        target = origin + prefix + ("/" + rest if rest else "/")
    return f"{target}?{query}" if query else target


def build_upstream_url(base: str, prefix: str, path: str, query: str) -> str:
    """Map a BRA GA4GH path onto the Ferrum base URL (which already includes the prefix)."""
    rest = path[len(prefix) :] if path.startswith(prefix) else path
    if not rest:
        rest = "/"
    elif not rest.startswith("/"):
        rest = "/" + rest
    target = base.rstrip("/") + rest
    if query:
        target = f"{target}?{query}"
    return target


async def maybe_proxy_ferrum(request: Request) -> Response | None:
    """Proxy DRS/WES to Ferrum when a URL is configured or resolved; else ``None``."""
    settings = get_settings()
    path = request.url.path
    is_drs = _below(path, _DRS_PREFIX) or _below(path, _DRS_API_PREFIX)
    bra_only = any(path.endswith(suffix) for suffix in _BRA_ONLY_DRS)
    wants_drs = is_drs and not bra_only
    wants_wes = _below(path, _WES_PREFIX) and (
        settings.service_registry_url or settings.ferrum_wes_url
    )
    if not wants_drs and not wants_wes:
        return None
    if _leaves_its_folder(request.scope.get("path", path)):
        return JSONResponse(status_code=400, content={"detail": "Unexpected path"})
    if denied := _sign_in_required(request, settings):
        # What a workflow service says about itself is public, as on Ferrum.
        if not (request.method == "GET" and path == f"{_WES_PREFIX}/service-info"):
            return denied
    bearer = ferrum_bearer(request)
    if wants_drs:
        if not ferrum_drs_configured(settings):
            return JSONResponse(status_code=503, content={"detail": DRS_NOT_CONFIGURED})
        base, from_registry = await _resolve_base(
            settings,
            artifact="drsservice",
            static_url=settings.ferrum_drs_url,
        )
        if not base:
            return JSONResponse(
                status_code=502,
                content={"detail": "service registry lookup failed for drsservice"},
            )
        return await _proxy(
            request,
            target=drs_upstream_url(base, path, request.url.query),
            base_url=base,
            bearer_token=bearer,
            follow_redirects=not from_registry,
        )
    if wants_wes:
        base, from_registry = await _resolve_base(
            settings,
            artifact="wes",
            static_url=settings.ferrum_wes_url,
        )
        if not base:
            return JSONResponse(
                status_code=502,
                content={"detail": "service registry lookup failed for wes"},
            )
        return await _proxy(
            request,
            target=build_upstream_url(base, _WES_PREFIX, path, request.url.query),
            base_url=base,
            bearer_token=bearer,
            follow_redirects=not from_registry,
        )
    return None


def _below(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def _leaves_its_folder(path: str) -> bool:
    """True for dot segments and backslashes, also when they are escaped once more.

    The HTTP client resolves ``..``, so such a path would reach Ferrum's other routes.
    """
    plain = unquote(unquote(path))
    return any(part in (".", "..") for part in re.split(r"[/\\]", plain)) or "\\" in plain


def _sign_in_required(request: Request, settings: Settings) -> Response | None:
    """401 unless the caller brings a token (BRA's DRS contract, as ``get_current_user``).

    Ferrum may serve metadata of unbound objects anonymously (Ferrum ADR-030); BRA's
    DRS and WES routes require sign-in. The token has to have the form of a passport:
    it is the one that is forwarded, and Ferrum verifies it. Without OIDC only explicit
    dev deployments pass.
    """
    if not settings.auth_enabled:
        if settings.allows_unauthenticated_dev and settings.is_production_runtime is not True:
            return None
    else:
        if passport_from_request(request):
            return None
    return JSONResponse(
        status_code=401,
        content={"detail": "Authentication required"},
        headers={"WWW-Authenticate": "Bearer"},
    )


def ferrum_drs_configured(settings: Settings | None = None) -> bool:
    """True when DRS traffic goes to Ferrum (static URL or service registry)."""
    settings = settings or get_settings()
    return bool(settings.service_registry_url or settings.ferrum_drs_url)


async def ingest_file_to_ferrum(request: Request, file_path: Path, name: str) -> Response:
    """Upload a server-side file to Ferrum as the caller and return the new DRS object.

    Used by BRA's ``/ingest/path``: the file is streamed to
    ``/api/v1/drs/ingest/file`` (memory use does not depend on file size), then the
    object is read back from ``/ga4gh/drs/v1/objects/{id}``. Ferrum records the caller
    as owner (owner isolation, ``[drs.isolation]``).
    """
    settings = get_settings()
    if not ferrum_drs_configured(settings):
        return JSONResponse(status_code=503, content={"detail": DRS_NOT_CONFIGURED})
    base, from_registry = await _resolve_base(
        settings, artifact="drsservice", static_url=settings.ferrum_drs_url
    )
    if not base:
        return JSONResponse(
            status_code=502,
            content={"detail": "service registry lookup failed for drsservice"},
        )
    origin = drs_origin(base)
    headers: dict[str, str] = {}
    if bearer := ferrum_bearer(request):
        headers["Authorization"] = f"Bearer {bearer}"
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(60.0, write=None, read=600.0),
        follow_redirects=not from_registry,
        transport=_transport,
    ) as client:
        try:
            with file_path.open("rb") as fh:
                upload = await client.post(
                    f"{origin}{_DRS_API_PREFIX}/ingest/file",
                    headers=headers,
                    data={"name": name},
                    files={"file": (name, fh, "application/octet-stream")},
                )
            if upload.status_code >= 400:
                return Response(
                    content=upload.content,
                    status_code=upload.status_code,
                    media_type=upload.headers.get("content-type"),
                )
            object_id = upload.json()["id"]
            obj = await client.get(f"{origin}{_DRS_PREFIX}/objects/{object_id}", headers=headers)
        except (httpx.RequestError, KeyError, ValueError) as exc:
            logger.warning("Ferrum ingest of %s failed: %s", file_path.name, exc)
            return JSONResponse(
                status_code=502,
                content={"detail": f"Ferrum ingest failed at {origin}: {exc}"},
            )
    return Response(
        content=obj.content,
        status_code=obj.status_code,
        media_type=obj.headers.get("content-type"),
    )


async def _resolve_base(
    settings: Settings,
    *,
    artifact: str,
    static_url: str | None,
) -> tuple[str | None, bool]:
    registry = settings.service_registry_url
    if not registry:
        return static_url, False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(10.0), follow_redirects=False) as client:
            url = await lookup_service_url(
                registry_url=registry,
                artifact=artifact,
                allowlist=list(settings.service_registry_host_allowlist),
                service_id=settings.service_registry_service_id,
                organization=settings.service_registry_organization,
                cache_ttl_seconds=settings.service_registry_cache_ttl_seconds,
                client=client,
                resolve_host=_resolve_host,
            )
        return url, True
    except (RegistryLookupError, httpx.HTTPError) as exc:
        if static_url:
            logger.warning(
                "service registry lookup failed for %s; using static fallback: %s",
                artifact,
                exc,
            )
            return static_url, False
        logger.warning("service registry lookup failed for %s: %s", artifact, exc)
        return None, True


def _resolve_host(host: str) -> list[str]:
    return [item[4][0] for item in socket.getaddrinfo(host, None)]


async def _proxy(
    request: Request,
    *,
    target: str,
    base_url: str,
    bearer_token: str | None,
    follow_redirects: bool = True,
) -> Response:
    """Forward a request and stream both bodies: memory use does not depend on file size."""
    headers: dict[str, str] = {}
    for key, value in request.headers.items():
        lowered = key.lower()
        if lowered in _HOP_BY_HOP or lowered == "authorization":
            continue
        headers[key] = value
    if bearer_token:
        headers["Authorization"] = f"Bearer {bearer_token}"
    elif auth := request.headers.get("authorization"):
        headers["Authorization"] = auth

    client = httpx.AsyncClient(
        timeout=httpx.Timeout(60.0),
        follow_redirects=follow_redirects,
        transport=_transport,
    )
    try:
        upstream = await client.send(
            client.build_request(
                request.method,
                target,
                headers=headers,
                content=request.stream(),
            ),
            stream=True,
        )
    except httpx.RequestError as exc:
        await client.aclose()
        logger.warning("Ferrum GA4GH proxy failed for %s: %s", target, exc)
        return JSONResponse(
            status_code=502,
            content={"detail": f"Ferrum unreachable at {base_url.rstrip('/')}: {exc}"},
        )

    async def body() -> AsyncIterator[bytes]:
        try:
            # Decoded bytes: content-encoding/length are dropped from the headers below.
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    resp_headers = {
        key: value for key, value in upstream.headers.items() if key.lower() not in _HOP_BY_HOP
    }
    return StreamingResponse(
        body(),
        status_code=upstream.status_code,
        headers=resp_headers,
        media_type=upstream.headers.get("content-type"),
    )
