"""Who may do what, asked at the running app with sign-in on.

Three people: a stranger without a valid token, Bob who is only signed in, and an
administrator. Every route is asked as a stranger, so a new one without a sign-in fails here.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import patch

import httpx
import pytest
import pytest_asyncio
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.core.limiter import limiter
from app.main import app
from app.services.auth_service import extract_roles

# Open on purpose: sign-in itself, health, and what describes the service.
OPEN_TO_EVERYONE = {
    "/",
    "/api/v1/auth/callback",
    "/api/v1/auth/login",
    "/api/v1/auth/logout",
    "/api/v1/auth/status",
    "/api/v1/gaia-x/compliance",
    "/api/v1/gaia-x/self-description",
    "/api/v1/health",
    "/api/v1/health/ready",
}

BOB = {"sub": "bob", "email": "bob@else.test", "roles": ["user"], "passports": [], "visas": []}
ADMIN = {**BOB, "sub": "root", "roles": ["admin"]}


@pytest_asyncio.fixture
async def site(db_session, monkeypatch) -> AsyncGenerator[dict, None]:
    """The app with sign-in on, in front of a Ferrum that writes down what it is asked."""
    settings = get_settings()
    monkeypatch.setattr(limiter, "enabled", False)
    monkeypatch.setattr(settings, "oidc_issuer", "https://idp.test")
    monkeypatch.setattr(settings, "oidc_client_id", "bra")
    monkeypatch.setattr(settings, "ferrum_drs_url", "http://ferrum.test/ga4gh/drs/v1")
    monkeypatch.setattr(settings, "ferrum_wes_url", "http://ferrum.test/ga4gh/wes/v1")
    monkeypatch.setattr(settings, "ferrum_bearer_token", "operator-token")
    asked: list[tuple[str, str]] = []

    def ferrum(request: httpx.Request) -> httpx.Response:
        asked.append((request.url.raw_path.decode(), request.headers.get("authorization", "")))
        return httpx.Response(200, json={"id": "01J", "name": "x", "size": 1})

    async def session() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    people: dict[str, dict] = {}

    def sign_in(user: dict | None) -> None:
        app.dependency_overrides.pop(get_current_user, None)
        if user is not None:
            app.dependency_overrides[get_current_user] = lambda: user

    app.dependency_overrides[get_db] = session
    with patch("app.services.ferrum_backend._transport", httpx.MockTransport(ferrum)):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            people.update(client=client, asked=asked, sign_in=sign_in, settings=settings)
            yield people
    app.dependency_overrides.clear()


def _routes() -> list[tuple[str, str]]:
    found = []
    for route in app.routes:
        if isinstance(route, APIRoute) and "{path:path}" not in route.path:
            found += [(method, route.path) for method in sorted(route.methods)]
    return found


async def test_every_route_asks_who_is_there(site) -> None:
    unasked = []
    for method, path in _routes():
        if path in OPEN_TO_EVERYONE:
            continue
        url = path.replace("{", "").replace("}", "").replace(":path", "")
        for headers in ({}, {"Authorization": "Bearer x"}, {"Authorization": "Bearer a.b.c"}):
            with patch("app.services.auth_service.AuthService.get_jwks", return_value={"keys": []}):
                response = await site["client"].request(method, url, headers=headers)
            if response.status_code != 401:
                unasked.append(f"{method} {path} {headers}: {response.status_code}")
    assert unasked == []
    assert site["asked"] == []


@pytest.mark.parametrize(
    ("headers", "cookies"),
    [
        ({}, {}),
        ({"Authorization": "Bearer x"}, {}),
        ({"Authorization": "Bearer "}, {}),
        ({"Authorization": "Basic eDp4"}, {}),
        ({}, {"session": "x"}),
    ],
)
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/drs/objects"),
        ("GET", "/ga4gh/drs/v1/objects/01J"),
        ("GET", "/api/v1/drs/objects/01J/stream"),
        ("POST", "/ga4gh/wes/v1/runs"),
        ("GET", "/ga4gh/wes/v1/runs"),
    ],
)
async def test_a_stranger_does_not_borrow_the_operators_token(
    site, method, path, headers, cookies
) -> None:
    name = site["settings"].session_cookie_name
    jar = {name: cookies["session"]} if cookies else {}
    response = await site["client"].request(method, path, headers=headers, cookies=jar)
    assert response.status_code == 401
    assert all("operator-token" not in auth for _, auth in site["asked"])
    assert site["asked"] == []


async def test_a_caller_goes_to_ferrum_as_themselves(site) -> None:
    for path in ("/api/v1/drs/objects", "/ga4gh/wes/v1/runs"):
        response = await site["client"].get(path, headers={"Authorization": "Bearer a.b.c"})
        assert response.status_code == 200
        assert site["asked"][-1] == (path, "Bearer a.b.c")
    # What a workflow service says about itself needs no sign-in, and gets no token.
    response = await site["client"].get("/ga4gh/wes/v1/service-info")
    assert response.status_code == 200
    assert site["asked"][-1] == ("/ga4gh/wes/v1/service-info", "")


@pytest.mark.parametrize(
    "path",
    [
        "/ga4gh/drs/v1/objects/%2e%2e/%2e%2e/%2e%2e/%2e%2e/admin/keys",
        "/ga4gh/drs/v1/..%2f..%2f..%2fadmin/keys",
        "/api/v1/drs/..%5c..%5c..%5cadmin/keys",
        "/ga4gh/wes/v1/%2e%2e/%2e%2e/%2e%2e/admin/keys",
        "/api/v1/drsx/../../admin",
    ],
)
async def test_the_way_to_ferrum_does_not_leave_drs_and_wes(site, path) -> None:
    url = httpx.URL("http://test", raw_path=path.encode())
    await site["client"].get(url, headers={"Authorization": "Bearer a.b.c"})
    for asked, _ in site["asked"]:
        assert asked.startswith(("/api/v1/drs/", "/ga4gh/drs/v1/", "/ga4gh/wes/v1/"))
        assert "admin" not in asked


OVERRIDE = {
    "module": "diagnosis",
    "raw_id": "HP:0001250",
    "target_system": "http://fhir.de/CodeSystem/bfarm/icd-10-gm",
    "target_code": "Z00.0",
}


async def test_code_mappings_for_everyone_are_an_administrators(site) -> None:
    site["sign_in"](BOB)
    made = await site["client"].post("/api/v1/terminology/overrides", json=OVERRIDE)
    assert made.status_code == 403, made.text
    site["sign_in"](ADMIN)
    made = await site["client"].post("/api/v1/terminology/overrides", json=OVERRIDE)
    assert made.status_code == 201, made.text
    path = f"/api/v1/terminology/overrides/{made.json()['id']}"
    site["sign_in"](BOB)
    assert (await site["client"].get("/api/v1/terminology/overrides")).status_code == 200
    assert (await site["client"].delete(path)).status_code == 403
    site["sign_in"](ADMIN)
    assert (await site["client"].delete(path)).status_code == 204


async def test_files_on_the_server_are_an_administrators(site, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(site["settings"], "drs_storage_path", str(tmp_path))
    (tmp_path / "alice.vcf").write_text("##fileformat=VCFv4.2\n")
    for user, wanted in ((BOB, 403), (ADMIN, 200)):
        site["sign_in"](user)
        response = await site["client"].post(
            "/api/v1/drs/ingest/path",
            data={"path": "alice.vcf"},
            headers={"Authorization": "Bearer a.b.c"},
        )
        assert response.status_code == wanted, response.text


async def _pseudonymize(site, user) -> str:
    from app.models.pseudonymization_mapping import PseudonymizationMapping

    async for db in app.dependency_overrides[get_db]():
        db.add(
            PseudonymizationMapping(
                mapping_id="m-1",
                encrypted_mapping=b"x",
                pseudonymized_text="PATIENT_1",
                user_id=user["sub"],
                team_id="org:a",
            )
        )
        await db.flush()
    return "m-1"


@pytest.mark.parametrize("setting", ["owner", "Owner ", "ownr", "", "everyone"])
async def test_an_unknown_setting_does_not_open_the_way_back_to_names(
    site, monkeypatch, setting
) -> None:
    alice = {**BOB, "sub": "alice"}
    mapping = await _pseudonymize(site, alice)
    monkeypatch.setattr(site["settings"], "depseudo_access", setting)
    for user in (BOB, {**BOB, "sub": None}):
        site["sign_in"](user)
        response = await site["client"].post(
            "/api/v1/pseudonymize/reverse", json={"mapping_id": mapping}
        )
        assert response.status_code == 403, response.text


async def test_solum_rights_come_from_the_settings(site, monkeypatch) -> None:
    site["sign_in"](BOB)
    record = {"pseudonym_id": "P-1", "sex": "FEMALE"}
    made = await site["client"].post("/api/v1/phenopackets", json=record)
    assert made.status_code == 201, made.text
    path = "/api/v1/phenopackets/P-1/solum-subject-link"
    for body in ({"capability": ["solum:cdr:link"]}, {"solum_subject_id": "patient/other"}):
        assert (await site["client"].post(path, json=body)).status_code == 403
    own = await site["client"].post(path, json={"solum_subject_id": "P-1"})
    assert own.status_code == 200
    site["sign_in"](ADMIN)


def test_a_role_in_another_program_is_no_role_here(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "oidc_client_id", "bra")
    claims = {"resource_access": {"grafana": {"roles": ["admin"]}}}
    assert extract_roles(claims) == []
    claims["resource_access"]["bra"] = {"roles": ["editor"]}
    assert extract_roles(claims) == ["editor"]
