"""Fixes from the external review of 16.12.2026 (DRS, Zenodo, compliance, probes, visas)."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator
from io import BytesIO
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from httpx import AsyncClient

# ── DRS: one object id, one owner ─────────────────────────────────────────


@pytest.fixture
def drs_user_mode(tmp_path, monkeypatch):
    from app.services import drs_service

    settings = MagicMock()
    settings.drs_storage_path = str(tmp_path)
    settings.drs_base_url = "http://test/ga4gh/drs/v1"
    monkeypatch.setattr("app.services.drs_service.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.services.drs_service.get_scope_filter", lambda user: {"user_id": user.get("sub")}
    )
    monkeypatch.setattr(
        "app.services.drs_service.get_scope_values",
        lambda user: {"user_id": user.get("sub"), "team_id": None},
    )
    return drs_service, tmp_path


A = {"sub": "user-a"}
B = {"sub": "user-b"}


async def _chunks(data: bytes) -> AsyncIterator[bytes]:
    yield data


@pytest.mark.asyncio
async def test_second_user_cannot_replace_first_users_object(drs_user_mode) -> None:
    drs, root = drs_user_mode
    oid = await drs.register_object_stream(
        "cohort.vcf", _chunks(b"A's data"), max_bytes=1 << 20, current_user=A
    )
    with pytest.raises(drs.ObjectOwnedByOther):
        await drs.register_object_stream(
            "cohort.vcf", _chunks(b"B's data"), max_bytes=1 << 20, current_user=B
        )
    with pytest.raises(drs.ObjectOwnedByOther):
        drs.register_object("cohort.vcf", b"B again", current_user=B)
    assert (root / oid).read_bytes() == b"A's data"
    assert drs.get_object(oid, current_user=A) is not None
    assert not list(root.glob(".upload-*"))  # refused upload left no temp file


@pytest.mark.asyncio
async def test_owner_may_replace_own_object(drs_user_mode) -> None:
    drs, root = drs_user_mode
    await drs.register_object_stream("x.txt", _chunks(b"v1"), max_bytes=100, current_user=A)
    await drs.register_object_stream("x.txt", _chunks(b"v2"), max_bytes=100, current_user=A)
    assert (root / "x.txt").read_bytes() == b"v2"


def test_path_registration_cannot_claim_someone_elses_object(drs_user_mode) -> None:
    drs, _ = drs_user_mode
    oid = drs.register_object("owned.txt", b"secret", current_user=A)
    with pytest.raises(drs.ObjectOwnedByOther):
        drs.register_object_from_path(oid, current_user=B)
    assert drs.get_object(oid, current_user=A) is not None
    assert drs.get_object(oid, current_user=B) is None


def test_list_reads_acl_once(drs_user_mode, monkeypatch) -> None:
    drs, _ = drs_user_mode
    for i in range(20):
        drs.register_object(f"f{i}.txt", b"x", current_user=A)
    calls = 0
    real = drs._load_acl

    def counting() -> dict[str, Any]:
        nonlocal calls
        calls += 1
        return real()

    monkeypatch.setattr(drs, "_load_acl", counting)
    assert len(drs.list_objects(current_user=A)) == 20
    assert calls == 1


@pytest.mark.asyncio
async def test_upload_of_taken_id_is_409(async_client: AsyncClient) -> None:
    from app.services import drs_service

    with patch.object(
        drs_service, "_check_may_write", side_effect=drs_service.ObjectOwnedByOther("x")
    ):
        r = await async_client.post(
            "/api/v1/drs/ingest/file",
            data={"name": "taken.txt"},
            files={"file": ("taken.txt", BytesIO(b"x"), "text/plain")},
        )
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_extract_metadata_stops_at_cap(async_client: AsyncClient, monkeypatch) -> None:
    monkeypatch.setattr("app.api.v1.endpoints.drs.MAX_EXTRACT_METADATA_SIZE", 1000)
    r = await async_client.post(
        "/api/v1/drs/objects/extract-metadata",
        files={"file": ("big.vcf", BytesIO(b"#" * 5000), "text/plain")},
    )
    assert r.status_code == 413


# ── Zenodo: the operator token is not a user credential ──────────────────

USER = {"sub": "u1", "email": "u1@example.org", "roles": ["user"]}
ADMIN = {"sub": "a1", "email": "a1@example.org", "roles": ["admin"]}


def test_zenodo_token_selection(monkeypatch) -> None:
    from app.api.v1.endpoints import fair_export

    settings = MagicMock()
    settings.zenodo_token = "operator-token"
    monkeypatch.setattr(fair_export, "get_settings", lambda: settings)
    pick = fair_export._zenodo_token_for
    assert pick(USER, None, None) is None
    assert pick(USER, "mine", None) == "mine"
    assert pick(USER, None, "mine-body") == "mine-body"
    assert pick(ADMIN, None, None) == "operator-token"
    assert pick(ADMIN, "mine", None) == "mine"


@pytest.mark.asyncio
async def test_zenodo_without_own_token_is_refused_for_users(
    async_client: AsyncClient, mock_current_user, monkeypatch
) -> None:
    from app.api.v1.endpoints import fair_export

    monkeypatch.setitem(mock_current_user, "roles", ["user"])
    settings = MagicMock()
    settings.zenodo_token = "operator-token"
    monkeypatch.setattr(fair_export, "get_settings", lambda: settings)
    with patch.object(fair_export.FAIRExportService, "create_export_package") as build:
        r = await async_client.post("/api/v1/fair-export/zenodo", json={"options": {"title": "t"}})
    assert r.status_code == 400
    build.assert_not_called()


@pytest.mark.asyncio
async def test_zenodo_error_body_not_returned(
    async_client: AsyncClient, mock_current_user, monkeypatch
) -> None:
    import httpx

    from app.api.v1.endpoints import fair_export

    monkeypatch.setitem(mock_current_user, "roles", ["user"])
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        seen["query"] = request.url.query
        return httpx.Response(401, text="secret upstream detail")

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        fair_export.httpx,
        "AsyncClient",
        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
    )
    with patch.object(
        fair_export.FAIRExportService,
        "create_export_package",
        new_callable=AsyncMock,
        return_value=b"zip",
    ):
        r = await async_client.post(
            "/api/v1/fair-export/zenodo",
            json={"options": {"title": "t"}},
            headers={"X-Zenodo-Token": "user-token"},
        )
    assert r.status_code == 502
    assert "secret upstream detail" not in r.text
    assert seen["auth"] == "Bearer user-token"
    assert b"access_token" not in seen["query"]


# ── Compliance and probes report configuration, not constants ────────────


@pytest.mark.asyncio
async def test_compliance_claims_nothing_by_default(async_client: AsyncClient) -> None:
    from app.core.config import get_settings

    s = get_settings()
    with (
        patch.object(s, "data_location", None),
        patch.object(s, "gdpr_alignment_declared", False),
    ):
        data = (await async_client.get("/api/v1/gaia-x/compliance")).json()
    assert data["data_location"] is None
    assert data["principles"]["gdpr_alignment"] is False
    assert data["version"] == s.version


@pytest.mark.asyncio
async def test_compliance_reports_operator_declarations(async_client: AsyncClient) -> None:
    from app.core.config import get_settings

    s = get_settings()
    with (
        patch.object(s, "data_location", "de"),
        patch.object(s, "gdpr_alignment_declared", True),
    ):
        data = (await async_client.get("/api/v1/gaia-x/compliance")).json()
    assert data["data_location"] == "DE"
    assert data["data_location_source"] == "operator"
    assert data["principles"]["gdpr_alignment"] is True


@pytest.mark.asyncio
async def test_health_does_not_claim_gaia_x(async_client: AsyncClient) -> None:
    data = (await async_client.get("/api/v1/health")).json()
    compliance = (await async_client.get("/api/v1/gaia-x/compliance")).json()
    assert data["gaia_x_alignment"] is compliance["gaia_x_ready"] is False


@pytest.mark.asyncio
async def test_readiness_hides_exception_text() -> None:
    from httpx import ASGITransport

    from app.core.database import get_db
    from app.main import app

    async def failing_db() -> AsyncIterator[MagicMock]:
        session = MagicMock()
        session.execute = AsyncMock(side_effect=RuntimeError("db.internal:5432 refused"))
        yield session

    app.dependency_overrides[get_db] = failing_db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as c:
            r = await c.get("/api/v1/health/ready")
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert r.status_code == 503
    assert "db.internal" not in r.text
    assert r.json() == {"status": "not_ready", "database": "disconnected"}


# ── Visas only from trusted issuers ───────────────────────────────────────


def _rsa_jwks() -> tuple[rsa.RSAPrivateKey, dict[str, Any]]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwk.update({"kid": "k1", "use": "sig", "alg": "RS256"})
    return key, {"keys": [jwk]}


def _visa(key, iss: str) -> str:
    now = int(time.time())
    return jwt.encode(
        {
            "iss": iss,
            "sub": "u",
            "iat": now,
            "exp": now + 600,
            "ga4gh_visa_v1": {"type": "AffiliationAndRole", "value": "faculty@evil.example"},
        },
        key,
        algorithm="RS256",
        headers={"kid": "k1"},
    )


def _service(issuers: list[str]) -> Any:  # noqa: ANN401
    from app.services.auth_service import AuthService

    service = AuthService()
    service.settings = MagicMock()
    service.settings.oidc_issuer = "https://broker.example"
    service.settings.ferrum_broker_url = None
    service.settings.ga4gh_visa_issuers = issuers
    return service


@pytest.mark.asyncio
async def test_visa_from_untrusted_issuer_is_dropped_without_fetch() -> None:
    key, jwks = _rsa_jwks()
    service = _service([])
    fetch = AsyncMock(return_value=jwks)
    with (
        patch.object(service, "_jwks_for_issuer", fetch),
        patch.object(service, "get_jwks", AsyncMock(return_value=jwks)),
    ):
        assert await service.verify_visa_jwt(_visa(key, "https://evil.example")) is None
    fetch.assert_not_called()


@pytest.mark.asyncio
async def test_visa_from_listed_issuer_is_accepted() -> None:
    key, jwks = _rsa_jwks()
    service = _service(["https://idp.partner.example"])
    with patch.object(service, "_jwks_for_issuer", AsyncMock(return_value=jwks)):
        visa = await service.verify_visa_jwt(_visa(key, "https://idp.partner.example/"))
    assert visa == {"type": "AffiliationAndRole", "value": "faculty@evil.example"}


@pytest.mark.asyncio
async def test_broker_visa_needs_broker_key() -> None:
    broker_key, broker_jwks = _rsa_jwks()
    other_key, _ = _rsa_jwks()
    service = _service([])
    with patch.object(service, "get_jwks", AsyncMock(return_value=broker_jwks)):
        ok = await service.verify_visa_jwt(_visa(broker_key, "https://broker.example"))
        forged = await service.verify_visa_jwt(_visa(other_key, "https://broker.example"))
    assert ok is not None
    assert forged is None
