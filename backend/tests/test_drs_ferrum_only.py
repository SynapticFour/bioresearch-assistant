"""BRA's DRS is Ferrum: no local store, a clear 503 without Ferrum, a client for BRA code."""

from __future__ import annotations

import json
from io import BytesIO
from unittest.mock import patch

import httpx
import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.services import ferrum_drs

FERRUM = "http://ferrum.test/ga4gh/drs/v1"


def _no_ferrum(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "ferrum_drs_url", None)
    monkeypatch.setattr(settings, "service_registry_url", None)


def _ferrum(monkeypatch: pytest.MonkeyPatch, token: str | None = "tok-1") -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "ferrum_drs_url", FERRUM)
    monkeypatch.setattr(settings, "service_registry_url", None)
    monkeypatch.setattr(settings, "ferrum_bearer_token", token)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/ga4gh/drs/v1/service-info"),
        ("GET", "/ga4gh/drs/v1/objects/abc"),
        ("GET", "/ga4gh/drs/v1/objects/abc/access/https"),
        ("GET", "/api/v1/drs/objects"),
        ("GET", "/api/v1/drs/objects/abc/stream"),
        ("POST", "/api/v1/drs/ingest/file"),
    ],
)
async def test_drs_without_ferrum_is_503_with_what_to_set(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch, method: str, path: str
) -> None:
    _no_ferrum(monkeypatch)
    response = await async_client.request(method, path)
    assert response.status_code == 503
    assert "FERRUM_DRS_URL" in response.json()["detail"]


@pytest.mark.asyncio
async def test_ingest_path_without_ferrum_is_503(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    _no_ferrum(monkeypatch)
    settings = get_settings()
    monkeypatch.setattr(settings, "drs_storage_path", str(tmp_path))
    (tmp_path / "x.vcf").write_text("##fileformat=VCFv4.2\n")
    response = await async_client.post("/api/v1/drs/ingest/path", data={"path": "x.vcf"})
    assert response.status_code == 503
    assert not list(tmp_path.glob("*.json")), "nothing may be registered locally"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "path", ["/api/v1/drs/objects/extract-metadata", "/ga4gh/drs/v1/objects/extract-metadata"]
)
async def test_extract_metadata_is_served_by_bra_without_ferrum(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    _no_ferrum(monkeypatch)
    response = await async_client.post(
        path, files={"file": ("x.fasta", BytesIO(b">seq1\nACGT\n"), "text/x-fasta")}
    )
    assert response.status_code == 200
    assert "format" in response.json() or "name" in response.json()
    if path.startswith("/ga4gh/"):
        assert response.headers.get("Deprecation")
        assert "/api/v1/drs/objects/extract-metadata" in response.headers.get("Link", "")


def _ferrum_mock(
    routes: dict[str, tuple[int, object]], seen: list[httpx.Request]
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        key = request.url.path
        status, body = routes.get(key, (404, {"msg": "not found"}))
        return httpx.Response(
            status, content=json.dumps(body).encode(), headers={"content-type": "application/json"}
        )

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_client_get_object_and_404(monkeypatch: pytest.MonkeyPatch) -> None:
    _ferrum(monkeypatch)
    seen: list[httpx.Request] = []
    routes = {"/ga4gh/drs/v1/objects/obj-1": (200, {"id": "obj-1", "size": 3})}
    with patch("app.services.ferrum_backend._transport", _ferrum_mock(routes, seen)):
        assert (await ferrum_drs.get_object(bearer="caller", object_id="obj-1"))["id"] == "obj-1"
        assert await ferrum_drs.get_object(bearer="caller", object_id="missing") is None
    assert seen[0].headers["Authorization"] == "Bearer caller"


@pytest.mark.asyncio
async def test_client_access_url_direct_and_by_access_id(monkeypatch: pytest.MonkeyPatch) -> None:
    _ferrum(monkeypatch)
    seen: list[httpx.Request] = []
    stream = "http://ferrum.test/api/v1/drs/objects/a/stream"
    routes = {
        "/ga4gh/drs/v1/objects/a": (
            200,
            {"id": "a", "access_methods": [{"type": "https", "access_url": {"url": stream}}]},
        ),
        "/ga4gh/drs/v1/objects/b": (
            200,
            {"id": "b", "access_methods": [{"type": "s3", "access_id": "s3-b"}]},
        ),
        "/ga4gh/drs/v1/objects/b/access/s3-b": (200, {"url": "https://bucket.test/b?sig=1"}),
    }
    with patch("app.services.ferrum_backend._transport", _ferrum_mock(routes, seen)):
        assert await ferrum_drs.get_access_url(bearer=None, object_id="a") == stream
        assert (
            await ferrum_drs.get_access_url(bearer=None, object_id="b")
            == "https://bucket.test/b?sig=1"
        )
        assert await ferrum_drs.get_access_url(bearer=None, object_id="none") is None


@pytest.mark.asyncio
async def test_client_list_objects_reads_ferrum_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    _ferrum(monkeypatch)
    seen: list[httpx.Request] = []
    routes = {"/api/v1/drs/objects": (200, [{"id": "a", "name": "a.vcf"}, {"id": "b"}])}
    with patch("app.services.ferrum_backend._transport", _ferrum_mock(routes, seen)):
        items = await ferrum_drs.list_objects(bearer="caller")
    assert [i["id"] for i in items] == ["a", "b"]
    assert str(seen[0].url).startswith("http://ferrum.test/api/v1/drs/objects?")


@pytest.mark.asyncio
async def test_client_without_ferrum_raises_503(monkeypatch: pytest.MonkeyPatch) -> None:
    _no_ferrum(monkeypatch)
    with pytest.raises(ferrum_drs.FerrumDrsError) as err:
        await ferrum_drs.get_object(bearer=None, object_id="x")
    assert err.value.status_code == 503


@pytest.mark.asyncio
async def test_client_refusal_keeps_status(monkeypatch: pytest.MonkeyPatch) -> None:
    _ferrum(monkeypatch)
    routes = {"/ga4gh/drs/v1/objects/secret": (403, {"msg": "not yours"})}
    with patch("app.services.ferrum_backend._transport", _ferrum_mock(routes, [])):
        with pytest.raises(ferrum_drs.FerrumDrsError) as err:
            await ferrum_drs.get_object(bearer="other", object_id="secret")
    assert err.value.status_code == 403
    assert "not yours" in str(err.value)


@pytest.mark.asyncio
async def test_old_paths_go_to_ferrum_with_deprecation_headers(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _ferrum(monkeypatch)
    seen: list[httpx.Request] = []
    routes = {
        "/api/v1/drs/objects": (200, []),
        "/api/v1/drs/objects/a/stream": (200, {}),
        "/ga4gh/drs/v1/objects/a": (200, {"id": "a"}),
    }
    with patch("app.services.ferrum_backend._transport", _ferrum_mock(routes, seen)):
        old_list = await async_client.get("/ga4gh/drs/v1/objects")
        old_stream = await async_client.get("/ga4gh/drs/v1/objects/a/stream")
        spec = await async_client.get("/ga4gh/drs/v1/objects/a")
    assert [r.url.path for r in seen] == [
        "/api/v1/drs/objects",
        "/api/v1/drs/objects/a/stream",
        "/ga4gh/drs/v1/objects/a",
    ]
    assert old_list.headers["link"] == '</api/v1/drs/objects>; rel="successor-version"'
    assert old_stream.headers["deprecation"].startswith("@")
    assert spec.status_code == 200
    assert "deprecation" not in spec.headers


@pytest.mark.asyncio
async def test_drs_without_token_is_401_when_sign_in_is_on(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ferrum may serve unbound metadata anonymously; BRA's DRS keeps requiring sign-in."""
    _ferrum(monkeypatch, token=None)
    settings = get_settings()
    monkeypatch.setattr(settings, "oidc_issuer", "https://idp.test/realms/lab")
    monkeypatch.setattr(settings, "oidc_client_id", "bra")
    seen: list[httpx.Request] = []
    routes = {"/ga4gh/drs/v1/objects/a": (200, {"id": "a"})}
    with patch("app.services.ferrum_backend._transport", _ferrum_mock(routes, seen)):
        anonymous = await async_client.get("/ga4gh/drs/v1/objects/a")
        signed_in = await async_client.get(
            "/ga4gh/drs/v1/objects/a", headers={"Authorization": "Bearer a.b.c"}
        )
    assert anonymous.status_code == 401
    assert signed_in.status_code == 200
    assert len(seen) == 1, "the anonymous request must not reach Ferrum"
    assert seen[0].headers["Authorization"] == "Bearer a.b.c"
