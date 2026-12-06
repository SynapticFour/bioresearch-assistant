"""Passport for Ferrum and the execution gate.

A static ``FERRUM_BEARER_TOKEN`` wins. Otherwise, when the broker URL and the
published demo persona are set, log in through the broker and cache the JWT
until shortly before it expires. The token is never logged.
"""

from __future__ import annotations

import base64
import json
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from app.core.config import get_settings

_lock = threading.Lock()
_cached_token = ""
_cached_until = 0.0


class PassportError(RuntimeError):
    """Login failed. The message has a status, not a token."""


class _Form(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.action = ""
        self.fields: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        data = {key: value or "" for key, value in attrs}
        if tag == "form" and not self.action:
            self.action = data.get("action", "")
        if tag == "input" and data.get("name"):
            self.fields[data["name"]] = data.get("value", "")


class _StopAtToken(urllib.request.HTTPRedirectHandler):
    def __init__(self) -> None:
        super().__init__()
        self.token_url = ""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> urllib.request.Request | None:
        if "access_token=" in newurl:
            self.token_url = newurl
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def clear_passport_cache() -> None:
    global _cached_token, _cached_until
    with _lock:
        _cached_token = ""
        _cached_until = 0.0


def _token_from_url(url: str) -> str:
    fragment = urllib.parse.urlparse(url).fragment
    values = urllib.parse.parse_qs(fragment).get("access_token") or []
    if not values or not values[0]:
        raise PassportError("broker redirect had no access_token")
    return values[0]


def _expiry(token: str) -> float:
    parts = token.split(".")
    if len(parts) < 2:
        return time.time() + 60
    pad = "=" * (-len(parts[1]) % 4)
    try:
        payload = json.loads(base64.urlsafe_b64decode(parts[1] + pad))
    except (json.JSONDecodeError, ValueError):
        return time.time() + 60
    exp = payload.get("exp")
    if isinstance(exp, (int, float)) and exp > 0:
        return float(exp) - 30
    return time.time() + 60


def _login(username: str, password: str, broker: str, return_url: str) -> str:
    stopper = _StopAtToken()
    jar = urllib.request.HTTPCookieProcessor()
    context = ssl.create_default_context()
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context),
        jar,
        stopper,
    )
    start = broker.rstrip("/") + "/login?return_url=" + urllib.parse.quote(return_url, safe="")
    try:
        response = opener.open(start, timeout=20)
        page = response.read()
        page_url = response.geturl()
    except urllib.error.HTTPError as exc:
        if stopper.token_url:
            return _token_from_url(stopper.token_url)
        raise PassportError(f"broker login failed: HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise PassportError("broker login failed: unreachable") from exc

    posted = False
    for _ in range(6):
        if stopper.token_url:
            break
        form = _Form()
        form.feed(page.decode(errors="replace"))
        if not form.action or (posted and "username" not in form.fields):
            break
        action = urllib.parse.urljoin(page_url, form.action)
        form.fields["username"] = username
        form.fields["password"] = password
        request = urllib.request.Request(
            action,
            data=urllib.parse.urlencode(form.fields).encode(),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        posted = True
        try:
            response = opener.open(request, timeout=20)
            page = response.read()
            page_url = response.geturl()
        except urllib.error.HTTPError as exc:
            if stopper.token_url:
                break
            raise PassportError(f"IdP login failed: HTTP {exc.code}") from exc
    if not stopper.token_url:
        raise PassportError("login finished without a passport redirect")
    token = _token_from_url(stopper.token_url)
    if token.count(".") < 2:
        raise PassportError("login returned a passport that is not a JWT")
    return token


def ferrum_bearer() -> str | None:
    """Return a bearer for Ferrum, or None when this process has no persona."""
    global _cached_token, _cached_until
    settings = get_settings()
    static = (settings.ferrum_bearer_token or "").strip()
    if static:
        return static
    broker = (settings.ferrum_broker_url or "").strip()
    user = (settings.ferrum_demo_user or "").strip()
    password = settings.ferrum_demo_password or ""
    if not broker or not user or not password:
        return None
    now = time.time()
    with _lock:
        if _cached_token and now < _cached_until:
            return _cached_token
    token = _login(
        user,
        password,
        broker,
        (settings.ferrum_broker_return_url or "https://localhost/").strip(),
    )
    with _lock:
        _cached_token = token
        _cached_until = _expiry(token)
    return token
