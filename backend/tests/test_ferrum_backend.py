"""Ferrum DRS/WES client: proxy when URLs are set; local store otherwise."""

from __future__ import annotations

from unittest.mock import patch

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.services.ferrum_backend import build_upstream_url


def test_build_upstream_url_strips_prefix() -> None:
    assert (
        build_upstream_url(
            "http://ferrum.test/ga4gh/drs/v1",
            "/ga4gh/drs/v1",
            "/ga4gh/drs/v1/objects/abc",
            "expand=true",
        )
        == "http://ferrum.test/ga4gh/drs/v1/objects/abc?expand=true"
    )


def test_build_upstream_url_service_info() -> None:
    assert (
        build_upstream_url(
            "http://ferrum.test/ga4gh/wes/v1/",
            "/ga4gh/wes/v1",
            "/ga4gh/wes/v1/service-info",
            "",
        )
        == "http://ferrum.test/ga4gh/wes/v1/service-info"
    )


def _mock(captured: dict[str, str], payload: bytes, status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["authorization"] = request.headers.get("Authorization", "")
        captured["content_len"] = str(len(request.read()))
        return httpx.Response(status, content=payload, headers={"content-type": "application/json"})

    return httpx.MockTransport(handler)


def _boom() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_drs_proxies_to_ferrum_when_url_set(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "ferrum_drs_url", "http://ferrum.test/ga4gh/drs/v1")
    monkeypatch.setattr(settings, "ferrum_wes_url", None)
    monkeypatch.setattr(settings, "ferrum_bearer_token", "tok-1")
    captured: dict[str, str] = {}
    payload = b'{"id":"org.ga4gh.ferrum.drs","type":{"artifact":"drs"}}'
    with patch("app.services.ferrum_backend._transport", _mock(captured, payload)):
        response = await async_client.get("/ga4gh/drs/v1/service-info")
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "org.ga4gh.ferrum.drs"
    assert "bioresearch" not in body["id"]
    assert captured["url"] == "http://ferrum.test/ga4gh/drs/v1/service-info"
    assert captured["authorization"] == "Bearer tok-1"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("bra_path", "ferrum_url"),
    [
        # Spec paths stay on /ga4gh/drs/v1.
        ("/ga4gh/drs/v1/objects/abc", "http://ferrum.test/ga4gh/drs/v1/objects/abc"),
        (
            "/ga4gh/drs/v1/objects/abc/access/https",
            "http://ferrum.test/ga4gh/drs/v1/objects/abc/access/https",
        ),
        # Ferrum-only DRS endpoints are under /api/v1/drs (Ferrum ADR-042, G7).
        ("/ga4gh/drs/v1/objects", "http://ferrum.test/api/v1/drs/objects"),
        ("/ga4gh/drs/v1/objects/abc/stream", "http://ferrum.test/api/v1/drs/objects/abc/stream"),
        ("/api/v1/drs/objects", "http://ferrum.test/api/v1/drs/objects"),
        ("/api/v1/drs/objects/abc/stream", "http://ferrum.test/api/v1/drs/objects/abc/stream"),
    ],
)
async def test_drs_paths_follow_ferrum_layout(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch, bra_path: str, ferrum_url: str
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "ferrum_drs_url", "http://ferrum.test/ga4gh/drs/v1")
    monkeypatch.setattr(settings, "ferrum_wes_url", None)
    captured: dict[str, str] = {}
    with patch("app.services.ferrum_backend._transport", _mock(captured, b"{}")):
        response = await async_client.get(bra_path)
    assert response.status_code == 200
    assert captured["url"] == ferrum_url


@pytest.mark.asyncio
async def test_wes_run_post_proxies_to_ferrum(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "ferrum_drs_url", None)
    monkeypatch.setattr(settings, "ferrum_wes_url", "http://ferrum.test/ga4gh/wes/v1")
    monkeypatch.setattr(settings, "ferrum_bearer_token", None)
    captured: dict[str, str] = {}
    with patch(
        "app.services.ferrum_backend._transport", _mock(captured, b'{"run_id":"ferrum-run-1"}')
    ):
        response = await async_client.post(
            "/ga4gh/wes/v1/runs",
            data={"workflow_url": "https://example.org/wf.wdl", "workflow_type": "WDL"},
        )
    assert response.status_code == 200
    assert response.json()["run_id"] == "ferrum-run-1"
    assert captured["method"] == "POST"
    assert captured["url"] == "http://ferrum.test/ga4gh/wes/v1/runs"
    assert int(captured["content_len"]) > 0


@pytest.mark.asyncio
async def test_ferrum_unreachable_is_502(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "ferrum_drs_url", "http://ferrum.test/ga4gh/drs/v1")
    monkeypatch.setattr(settings, "ferrum_wes_url", None)
    with patch("app.services.ferrum_backend._transport", _boom()):
        response = await async_client.get("/ga4gh/drs/v1/objects/abc")
    assert response.status_code == 502
    assert "Ferrum unreachable" in response.json()["detail"]
