"""The API's description must be readable, and must not depend on dev mode.

`expose_docs` used to be `allows_unauthenticated_dev or debug`, which put the document
everywhere it was not needed and nowhere it was. On a local unauthenticated deploy you
can read the source; on the hardened demo, where an integrator actually looks, there
was no document at all.

It has its own setting now. These tests hold it to three things: the document is served
by default, it is complete enough to build against, and turning the setting off really
does remove it -- so an operator who has a reason to hide the surface still can.
"""

from __future__ import annotations

import pathlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import create_application


def _app(monkeypatch: pytest.MonkeyPatch, expose: bool | None = None) -> FastAPI:
    """A fresh app, because the docs routes are decided when FastAPI is constructed."""
    if expose is not None:
        monkeypatch.setenv("EXPOSE_API_DOCS", "true" if expose else "false")
    from app.core import config

    config.get_settings.cache_clear()
    # Not a reload of app.main: later tests would then set their overrides on another app
    # than the one their client talks to.
    return create_application()


def test_the_document_is_served_by_default(monkeypatch) -> None:
    monkeypatch.delenv("EXPOSE_API_DOCS", raising=False)
    with TestClient(_app(monkeypatch)) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200, response.text
        document = response.json()
        assert document["openapi"].startswith("3."), document["openapi"]
        assert document["paths"], "a document with no paths is not a description"


def test_nothing_is_hidden_from_the_description(monkeypatch) -> None:
    """FastAPI generates the document from the routes, so it cannot drift the way a
    hand-written one can. It has exactly one hole: `include_in_schema=False`, which
    leaves a route callable and invisible. So that is what this watches.

    Two earlier versions of this test tried to compare app.routes against the document
    instead. The first keyed on a "/api/" prefix that matches nothing here and passed
    while the whole router was hidden; the second keyed on FastAPI's APIRoute class,
    which this version of FastAPI no longer puts on app.routes for included routers.
    Both were green for the wrong reason. Watching the one documented way to hide a
    route needs no knowledge of FastAPI's internals and does not rot with its version.
    """
    source = pathlib.Path(__file__).resolve().parents[1] / "app"
    hidden: list[str] = []
    for file in sorted(source.rglob("*.py")):
        for number, line in enumerate(file.read_text().splitlines(), 1):
            if "include_in_schema=False" in line:
                hidden.append(f"{file.relative_to(source)}:{number}")

    # The WES stub answers 503 with "workflows run on Ferrum's WES" and is a signpost
    # rather than an endpoint. Anything else hidden should be argued for here first.
    allowed = {"main.py"}
    unexplained = [where for where in hidden if where.split(":")[0] not in allowed]
    assert not unexplained, (
        f"{len(unexplained)} route(s) are hidden from the API description without a "
        f"reason recorded in this test: {unexplained}. A route that is callable and "
        "undocumented is the hole this file exists to keep shut."
    )


def test_the_description_covers_the_whole_api(monkeypatch) -> None:
    """A document that lost most of its paths would still parse and still be served."""
    monkeypatch.delenv("EXPOSE_API_DOCS", raising=False)
    with TestClient(_app(monkeypatch)) as client:
        paths = client.get("/openapi.json").json()["paths"]
    assert len(paths) >= 50, (
        f"the description lists only {len(paths)} paths; this API had 68. Either a "
        "large part of it stopped being documented, or it genuinely shrank -- and if "
        "it shrank, lower this number deliberately."
    )


def test_an_operator_can_still_turn_it_off(monkeypatch) -> None:
    with TestClient(_app(monkeypatch, expose=False)) as client:
        assert client.get("/openapi.json").status_code == 404
        assert client.get("/docs").status_code == 404
