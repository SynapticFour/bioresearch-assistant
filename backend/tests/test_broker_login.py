"""Broker login URL. The browser uses the same broker entry as Ferrum."""

from urllib.parse import parse_qs, urlparse

from app.services.broker_login import broker_authorize_url


def test_authorize_url_is_the_broker_pkce_entry() -> None:
    url = broker_authorize_url(
        broker_public="https://broker.example",
        return_url="https://demo.example/bra/api/v1/auth/callback",
        state="state-1",
        nonce="nonce-1",
        challenge="challenge-1",
        login_hint="researcher",
    )
    parsed = urlparse(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == "broker.example"
    assert parsed.path == "/login/keycloak"
    query = parse_qs(parsed.query)
    assert query["return_url"] == ["https://demo.example/bra/api/v1/auth/callback"]
    assert query["response_mode"] == ["query"]
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"] == ["challenge-1"]
    assert query["state"] == ["state-1"]
    assert query["nonce"] == ["nonce-1"]
    assert query["login_hint"] == ["researcher"]
