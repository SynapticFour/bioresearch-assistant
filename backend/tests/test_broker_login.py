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


def test_authorize_url_passes_silent_prompt() -> None:
    url = broker_authorize_url(
        broker_public="https://broker.example",
        return_url="https://demo.example/bra/api/v1/auth/callback",
        state="s",
        nonce="n",
        challenge="c",
        prompt="none",
    )
    assert parse_qs(urlparse(url).query)["prompt"] == ["none"]
    plain = broker_authorize_url(
        broker_public="https://broker.example",
        return_url="https://demo.example/bra/api/v1/auth/callback",
        state="s",
        nonce="n",
        challenge="c",
        prompt="consent",
    )
    assert "prompt" not in parse_qs(urlparse(plain).query)


def test_logout_url_goes_through_the_broker() -> None:
    from app.services.broker_login import broker_logout_url

    url = broker_logout_url(
        broker_public="https://broker.example/",
        return_url="https://demo.example/bra/login?sso=0",
        id_token="id.tok.en",
    )
    parsed = urlparse(url)
    assert parsed.path == "/logout"
    query = parse_qs(parsed.query)
    assert query["return_url"] == ["https://demo.example/bra/login?sso=0"]
    assert query["id_token_hint"] == ["id.tok.en"]
