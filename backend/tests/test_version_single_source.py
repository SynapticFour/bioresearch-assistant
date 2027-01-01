"""All version literals agree with ``app.__version__`` (one place to bump)."""

import json
import re
from pathlib import Path

from app import __version__

ROOT = Path(__file__).resolve().parents[2]


def test_pyproject_matches() -> None:
    text = (ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'^version = "([^"]+)"', text, re.M).group(1) == __version__


def test_frontend_package_matches() -> None:
    pkg = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert pkg["version"] == __version__


def test_build_defaults_match() -> None:
    for rel, pattern in (
        ("backend/Dockerfile", r"ARG APP_VERSION=(\S+)"),
        ("backend/Dockerfile.demo", r"ARG APP_VERSION=(\S+)"),
        ("frontend/Dockerfile", r"ARG VITE_APP_VERSION=(\S+)"),
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert re.search(pattern, text).group(1) == __version__, rel


def test_the_full_stack_starts_without_settings() -> None:
    """`make up` after a fresh clone: no .env yet, and maybe no published image of this version."""
    text = (ROOT / "docker-compose.full.yml").read_text(encoding="utf-8")
    assert "BRA_VERSION" not in text
    assert f"${{APP_VERSION:-{__version__}}}" in text


def test_settings_default_matches() -> None:
    from app.core.config import Settings

    assert Settings.model_fields["version"].default == __version__
