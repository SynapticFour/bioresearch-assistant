"""Tests for configurable isolation (user/team/open)."""

from unittest.mock import patch

import pytest
from httpx import AsyncClient

from app.core.auth import get_current_user
from app.main import app

USER_A = {
    "sub": "user-a",
    "email": "a@test.de",
    "roles": [],
    "passports": [],
    "visas": [],
}
USER_B = {
    "sub": "user-b",
    "email": "b@test.de",
    "roles": [],
    "passports": [],
    "visas": [],
}
USER_C_INST = {
    "sub": "user-c",
    "email": "c@institute.example",
    "roles": [],
    "passports": [],
    "visas": [],
}
USER_D_INST = {
    "sub": "user-d",
    "email": "d@institute.example",
    "roles": [],
    "passports": [],
    "visas": [],
}

PAPER_A = {
    "pmid": "isolation-test-001",
    "title": "Paper von User A",
    "abstract": "Abstract A",
    "authors": ["User A"],
    "year": "2024",
    "journal": "Test Journal",
}

PAPER_TEAM = {
    "pmid": "isolation-test-002",
    "title": "Team Paper Institute",
    "abstract": "Abstract Team",
    "authors": ["User C"],
    "year": "2024",
    "journal": "Test Journal",
}


async def _override_user_a() -> dict:
    return USER_A


async def _override_user_b() -> dict:
    return USER_B


async def _override_user_c() -> dict:
    return USER_C_INST


async def _override_user_d() -> dict:
    return USER_D_INST


@pytest.mark.asyncio
async def test_scope_filter_user_mode() -> None:
    """get_scope_filter returns user_id in user mode."""
    from app.core.isolation import get_scope_filter

    with patch("app.core.isolation.get_settings") as m:
        m.return_value.isolation_mode = "user"
        scope = get_scope_filter(USER_A)
    assert scope == {"user_id": "user-a"}


@pytest.mark.asyncio
async def test_scope_filter_team_mode() -> None:
    """get_scope_filter returns team_id in team mode."""
    from app.core.isolation import get_scope_filter

    with patch("app.core.isolation.get_settings") as m:
        m.return_value.isolation_mode = "team"
        scope = get_scope_filter(USER_C_INST)
    # No visa, group or organization claim: a team of one, never the mail domain.
    assert scope == {"team_id": "user:user-c"}


@pytest.mark.asyncio
async def test_scope_filter_open_mode() -> None:
    """get_scope_filter returns empty dict in open mode."""
    from app.core.isolation import get_scope_filter

    with patch("app.core.isolation.get_settings") as m:
        m.return_value.isolation_mode = "open"
        scope = get_scope_filter(USER_A)
    assert scope == {}


@pytest.mark.asyncio
async def test_scope_filter_unknown_mode_fails_closed() -> None:
    """Unknown ISOLATION_MODE is treated as user, not open."""
    from app.core.isolation import get_scope_filter

    with patch("app.core.isolation.get_settings") as m:
        m.return_value.isolation_mode = "typo"
        scope = get_scope_filter(USER_A)
    assert scope == {"user_id": "user-a"}


@pytest.mark.asyncio
async def test_extract_team_id_ignores_email_domain() -> None:
    """Two accounts at one mail domain do not share a team without a team claim."""
    from app.core.isolation import _extract_team_id

    other = {**USER_C_INST, "sub": "user-d", "email": "d@institute.example"}
    assert _extract_team_id(USER_C_INST) == "user:user-c"
    assert _extract_team_id(other) == "user:user-d"


@pytest.mark.asyncio
async def test_extract_team_id_from_ga4gh_passport() -> None:
    """Team ID is extracted from GA4GH Passport visa."""
    from app.core.isolation import _extract_team_id

    user_with_passport = {
        "sub": "user-passport",
        "email": "researcher@institute.example",
        "visas": [
            {
                "type": "AffiliationAndRole",
                "value": "faculty@institute.example",
            }
        ],
    }
    team_id = _extract_team_id(user_with_passport)
    assert team_id == "org:faculty@institute.example"


@pytest.mark.asyncio
async def test_extract_team_id_from_idp_groups() -> None:
    """Team ID prefers IdP groups (Entra / Keycloak) over email domain."""
    from app.core.isolation import _extract_team_id

    user = {
        "sub": "entra-user",
        "email": "c@institute.example",
        "groups": ["research-group"],
        "groups_prefix": "group:",
    }
    assert _extract_team_id(user) == "group:research-group"


@pytest.mark.asyncio
async def test_extract_team_id_from_prefixed_groups() -> None:
    from app.core.isolation import _extract_team_id

    user = {
        "sub": "kc-user",
        "groups": ["group:lab-a"],
        "groups_prefix": "group:",
    }
    assert _extract_team_id(user) == "group:lab-a"


@pytest.mark.asyncio
async def test_auth_me_includes_isolation_info(async_client: AsyncClient) -> None:
    """GET /auth/me returns isolation_mode, team_id and scope."""
    resp = await async_client.get("/api/v1/auth/me")
    assert resp.status_code == 200
    data = resp.json()
    assert "isolation_mode" in data
    assert "team_id" in data
    assert "scope" in data


@pytest.mark.asyncio
async def test_user_isolation_shows_own_papers(async_client: AsyncClient) -> None:
    """In user mode, user sees their own papers."""
    app.dependency_overrides[get_current_user] = _override_user_a
    try:
        with patch("app.core.isolation.get_settings") as m:
            m.return_value.isolation_mode = "user"
            resp_post = await async_client.post(
                "/api/v1/library/papers",
                json=PAPER_A,
            )
        assert resp_post.status_code in (200, 201)
        resp = await async_client.get("/api/v1/library/papers")
        assert resp.status_code == 200
        titles = [p["title"] for p in resp.json()]
        assert "Paper von User A" in titles
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_user_isolation_hides_other_papers(async_client: AsyncClient) -> None:
    """In user mode, user B does not see papers from user A."""
    app.dependency_overrides[get_current_user] = _override_user_a
    try:
        with patch("app.core.isolation.get_settings") as m:
            m.return_value.isolation_mode = "user"
            await async_client.post("/api/v1/library/papers", json=PAPER_A)
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    app.dependency_overrides[get_current_user] = _override_user_b
    try:
        with patch("app.core.isolation.get_settings") as m:
            m.return_value.isolation_mode = "user"
            resp = await async_client.get("/api/v1/library/papers")
        assert resp.status_code == 200
        titles = [p["title"] for p in resp.json()]
        assert "Paper von User A" not in titles
    finally:
        app.dependency_overrides.pop(get_current_user, None)


async def _team_shared_with_d(user_c: dict, user_d: dict, client: AsyncClient) -> bool:
    async def as_c() -> dict:
        return user_c

    async def as_d() -> dict:
        return user_d

    app.dependency_overrides[get_current_user] = as_c
    try:
        with patch("app.core.isolation.get_settings") as m:
            m.return_value.isolation_mode = "team"
            await client.post("/api/v1/library/papers", json=PAPER_TEAM)
    finally:
        app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides[get_current_user] = as_d
    try:
        with patch("app.core.isolation.get_settings") as m:
            m.return_value.isolation_mode = "team"
            resp = await client.get("/api/v1/library/papers")
        assert resp.status_code == 200
        return "Team Paper Institute" in [p["title"] for p in resp.json()]
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_team_isolation_shares_within_group(async_client: AsyncClient) -> None:
    """In team mode, members of one IdP group see the same papers."""
    c = {**USER_C_INST, "groups": ["lab-1"]}
    d = {**USER_D_INST, "groups": ["lab-1"]}
    assert await _team_shared_with_d(c, d, async_client)


@pytest.mark.asyncio
async def test_team_isolation_mail_domain_alone_does_not_share(async_client: AsyncClient) -> None:
    """Same mail domain, no team claim: nothing is shared."""
    assert not await _team_shared_with_d(USER_C_INST, USER_D_INST, async_client)


@pytest.mark.asyncio
async def test_team_isolation_hides_from_other_domain(async_client: AsyncClient) -> None:
    """In team mode, test.de does not see institute.example papers."""
    app.dependency_overrides[get_current_user] = _override_user_c
    try:
        with patch("app.core.isolation.get_settings") as m:
            m.return_value.isolation_mode = "team"
            await async_client.post("/api/v1/library/papers", json=PAPER_TEAM)
    finally:
        app.dependency_overrides.pop(get_current_user, None)

    app.dependency_overrides[get_current_user] = _override_user_a
    try:
        with patch("app.core.isolation.get_settings") as m:
            m.return_value.isolation_mode = "team"
            resp = await async_client.get("/api/v1/library/papers")
        assert resp.status_code == 200
        titles = [p["title"] for p in resp.json()]
        assert "Team Paper Institute" not in titles
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.mark.asyncio
async def test_wes_blast_run_hidden_from_other_user(db_session) -> None:
    """User B cannot read a WES/BLAST run owned by user A (no IDOR)."""
    from app.schemas.wes import RunRequest, State
    from app.services import wes_service

    req = RunRequest(
        workflow_url="blast",
        workflow_type="BLAST",
        workflow_type_version="1.0",
        workflow_params={"database": "nt"},
        workflow_engine="blast",
    )
    run_id = await wes_service.create_run(db_session, req, current_user=USER_A)
    await db_session.flush()
    own = await wes_service.get_run(db_session, str(run_id), current_user=USER_A)
    other = await wes_service.get_run(db_session, str(run_id), current_user=USER_B)
    assert own is not None
    assert own.state == State.QUEUED.value
    assert other is None


@pytest.mark.asyncio
async def test_open_mode_shows_all(async_client: AsyncClient) -> None:
    """In open mode, list papers returns 200."""
    with patch("app.core.isolation.get_settings") as m:
        m.return_value.isolation_mode = "open"
        resp = await async_client.get("/api/v1/library/papers")
    assert resp.status_code == 200
