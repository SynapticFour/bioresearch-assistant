"""Browser login against the GA4GH broker, the same path Ferrum uses.

The broker redirects to the institute IdP (Keycloak on this demo). An existing
IdP session skips the password form. The callback exchanges a one-time code
for the caller's passport. BRA does not mint that passport and does not sign
in as a shared persona.
"""

from __future__ import annotations

from urllib.parse import urlencode

import httpx


def broker_authorize_url(
    *,
    broker_public: str,
    return_url: str,
    state: str,
    nonce: str,
    challenge: str,
    login_hint: str | None = None,
    prompt: str | None = None,
) -> str:
    """Public broker URL the browser opens. ``return_url`` is the public callback.

    ``prompt="none"`` asks for a silent sign-in: an existing IdP session signs
    the user in, otherwise the broker answers ``error=login_required``.
    """
    params = {
        "return_url": return_url,
        "response_mode": "query",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    hint = (login_hint or "").strip()
    if hint:
        params["login_hint"] = hint
    if prompt in ("none", "login"):
        params["prompt"] = prompt
    return f"{broker_public.rstrip('/')}/login/keycloak?{urlencode(params)}"


def broker_logout_url(*, broker_public: str, return_url: str, id_token: str | None) -> str:
    """Broker logout: ends the IdP session, then returns to ``return_url``."""
    params = {"return_url": return_url}
    if id_token:
        params["id_token_hint"] = id_token
    return f"{broker_public.rstrip('/')}/logout?{urlencode(params)}"


# Answers to prompt=none when there is no IdP session. Not a failure.
SILENT_LOGIN_ERRORS = frozenset(
    {"login_required", "interaction_required", "consent_required", "account_selection_required"}
)


async def exchange_broker_code(
    *,
    token_url: str,
    code: str,
    redirect_uri: str,
    verifier: str,
) -> dict:
    """Exchange the one-time code. The body is the broker token JSON."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": verifier,
            },
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
        )
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("broker token response was not an object")
    return payload


async def broker_userinfo_ok(*, userinfo_url: str, token: str) -> bool:
    """True when the broker still accepts this passport."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            response = await client.get(
                userinfo_url,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            )
        except httpx.HTTPError:
            return False
    return response.status_code == 200
