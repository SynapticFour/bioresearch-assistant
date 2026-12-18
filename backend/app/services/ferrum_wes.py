"""Client for Ferrum's WES (Ferrum ADR-043 profile ``compute``).

BRA runs no workflow engine of its own. BLAST and PhenoFlow submit runs to Ferrum's
WES as the caller (the caller's token is forwarded), read state and run log there,
and download output files from Ferrum's ``/api/v1/wes/runs/{id}/outputs/files/{file_id}``.
Ferrum keeps each run to its owner.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import get_settings
from app.services import ferrum_backend

logger = logging.getLogger(__name__)

WES_PREFIX = "/ga4gh/wes/v1"
WES_API_PREFIX = "/api/v1/wes"
TERMINAL_STATES = frozenset({"COMPLETE", "EXECUTOR_ERROR", "SYSTEM_ERROR", "CANCELED", "PREEMPTED"})


class FerrumWesError(RuntimeError):
    """Ferrum WES is not configured, not reachable, or refused the request."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class WesBase:
    spec: str  # .../ga4gh/wes/v1
    api: str  # .../api/v1/wes
    follow_redirects: bool


def ferrum_wes_configured() -> bool:
    settings = get_settings()
    return bool(settings.service_registry_url or settings.ferrum_wes_url)


async def _base() -> WesBase:
    settings = get_settings()
    base, from_registry = await ferrum_backend._resolve_base(  # noqa: SLF001
        settings, artifact="wes", static_url=settings.ferrum_wes_url
    )
    if not base:
        raise FerrumWesError(
            "Workflows run on Ferrum's WES. Set FERRUM_WES_URL (or a service registry).",
            status_code=503,
        )
    spec = base.rstrip("/")
    if not spec.endswith(WES_PREFIX):
        spec = spec + WES_PREFIX
    origin = spec[: -len(WES_PREFIX)]
    return WesBase(spec=spec, api=origin + WES_API_PREFIX, follow_redirects=not from_registry)


def _headers(bearer: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {bearer}"} if bearer else {}


def _client(base: WesBase, timeout: float = 60.0) -> httpx.AsyncClient:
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
    raise FerrumWesError(
        f"Ferrum WES {what}: HTTP {resp.status_code}: {msg}"[:500],
        status_code=resp.status_code if resp.status_code in (400, 401, 403, 404) else 502,
    )


async def submit_run(
    *,
    bearer: str | None,
    workflow_url: str,
    workflow_type: str,
    workflow_type_version: str,
    workflow_params: dict[str, Any] | None = None,
    tags: dict[str, str] | None = None,
    attachments: list[tuple[str, bytes]] | None = None,
) -> str:
    """POST /runs (multipart, WES 1.1). Returns Ferrum's run id."""
    base = await _base()
    data = {
        "workflow_url": workflow_url,
        "workflow_type": workflow_type,
        "workflow_type_version": workflow_type_version,
        "workflow_params": json.dumps(workflow_params or {}),
        "tags": json.dumps(tags or {}),
    }
    files = [
        ("workflow_attachment", (name, content, "application/octet-stream"))
        for name, content in (attachments or [])
    ]
    async with _client(base) as client:
        try:
            resp = await client.post(
                f"{base.spec}/runs",
                headers=_headers(bearer),
                data=data,
                files=files or None,
            )
        except httpx.RequestError as exc:
            raise FerrumWesError(f"Ferrum WES not reachable at {base.spec}: {exc}") from exc
    _raise_for(resp, "POST /runs")
    try:
        return str(resp.json()["run_id"])
    except (ValueError, KeyError) as exc:
        raise FerrumWesError(f"Ferrum WES answered without run_id: {resp.text[:200]}") from exc


async def get_run(*, bearer: str | None, run_id: str) -> dict[str, Any]:
    """GET /runs/{run_id}: the WES run log (state, outputs, request)."""
    base = await _base()
    async with _client(base) as client:
        try:
            resp = await client.get(f"{base.spec}/runs/{run_id}", headers=_headers(bearer))
        except httpx.RequestError as exc:
            raise FerrumWesError(f"Ferrum WES not reachable at {base.spec}: {exc}") from exc
    _raise_for(resp, f"GET /runs/{run_id}")
    return resp.json()


async def get_state(*, bearer: str | None, run_id: str) -> str:
    """GET /runs/{run_id}/status → state (UNKNOWN when Ferrum does not answer)."""
    base = await _base()
    async with _client(base, timeout=15.0) as client:
        try:
            resp = await client.get(f"{base.spec}/runs/{run_id}/status", headers=_headers(bearer))
        except httpx.RequestError as exc:
            logger.warning("Ferrum WES status for %s failed: %s", run_id, exc)
            return "UNKNOWN"
    if resp.status_code >= 400:
        return "UNKNOWN"
    return str(resp.json().get("state") or "UNKNOWN")


def find_output(run_log: dict[str, Any], name: str) -> dict[str, Any] | None:
    """The output file entry called ``name`` in a Ferrum run log, if any."""
    outputs = run_log.get("outputs") or {}
    for group in ("output_files", "result_files", "files"):
        for entry in outputs.get(group) or []:
            if isinstance(entry, dict) and entry.get("name") == name:
                return entry
    return None


async def download_output(*, bearer: str | None, run_id: str, file_id: str) -> bytes:
    """GET /api/v1/wes/runs/{run_id}/outputs/files/{file_id} (Ferrum extension)."""
    base = await _base()
    async with _client(base, timeout=300.0) as client:
        try:
            resp = await client.get(
                f"{base.api}/runs/{run_id}/outputs/files/{file_id}", headers=_headers(bearer)
            )
        except httpx.RequestError as exc:
            raise FerrumWesError(f"Ferrum WES not reachable at {base.api}: {exc}") from exc
    _raise_for(resp, f"output file {file_id}")
    return resp.content
