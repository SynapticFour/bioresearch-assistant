"""A customer's first start: compose files that load, an installer that keeps what it finds."""

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ["docker-compose.yml", "docker-compose.full.yml", "docker-compose.prod.yml"]
# What .env has to contain before production starts. install.sh asks for the same values.
REQUIRED = {"BRA_VERSION", "DB_PASSWORD", "PSEUDONYMIZATION_ENCRYPTION_KEY"}


@pytest.fixture
def installer():
    spec = importlib.util.spec_from_file_location("installer", ROOT / "install.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", COMPOSE)
def test_nothing_is_required_that_a_first_start_does_not_need(name: str) -> None:
    """Compose checks `${X:?}` in every service, also in profiles nobody asked for."""
    required = set(re.findall(r"\$\{([A-Z_]+):\?", (ROOT / name).read_text("utf-8")))
    assert required <= (REQUIRED if "prod" in name else set())


def test_example_and_installer_name_what_production_needs() -> None:
    example = (ROOT / ".env.example").read_text("utf-8")
    script = (ROOT / "install.sh").read_text("utf-8")
    for key in REQUIRED:
        assert re.search(rf"^{key}=", example, re.M)
        assert f'"{key} ' in script


def test_first_settings_are_complete_and_secret(installer, tmp_path: Path) -> None:
    env = installer.write_env(tmp_path, installer.settings(True, False, {}))
    assert len(env["PSEUDONYMIZATION_ENCRYPTION_KEY"]) == 64
    assert env["INSTITUTION"] == "Meine Institution"
    assert env["COMPOSE_PROFILES"] == "ollama"
    assert (tmp_path / ".env").stat().st_mode & 0o077 == 0


def test_the_backend_starts_with_these_settings(
    installer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.config import Settings

    env = installer.write_env(tmp_path, installer.settings(True, True, {}))
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    settings = Settings()
    settings.assert_runtime_hardened()
    assert settings.cors_origins == ["http://localhost:3000", "http://127.0.0.1:3000"]


def test_production_starts_with_the_settings_of_the_handbook(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Until v0.2.23 it refused every password, because the database user is called bioresearch."""
    from app.core.config import Settings

    for key, value in {
        "ENVIRONMENT": "production",
        "DEPLOYMENT": "",
        "ISOLATION_MODE": "user",
        "PSEUDONYMIZATION_ENCRYPTION_KEY": "a" * 64,
        "OIDC_ISSUER": "https://idp.example.org",
        "OIDC_CLIENT_ID": "bra",
        "DATABASE_URL": "postgresql+asyncpg://bioresearch:f00d@postgres:5432/bioresearch",
    }.items():
        monkeypatch.setenv(key, value)
    Settings().assert_runtime_hardened()
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://x:bioresearch@postgres:5432/x")
    with pytest.raises(RuntimeError, match="DB_PASSWORD"):
        Settings().assert_runtime_hardened()


def test_a_second_run_changes_nothing(installer, tmp_path: Path) -> None:
    installer.write_env(tmp_path, installer.settings(True, False, {}))
    first = (tmp_path / ".env").read_text()
    old = installer.read_env(tmp_path / ".env")
    installer.write_env(tmp_path, installer.settings(True, False, old))
    assert (tmp_path / ".env").read_text() == first


def test_settings_of_an_old_installer_are_repaired(installer, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(
        "APP_VERSION=0.2.0\nENVIRONMENT=production\nDEPLOYMENT=local\n"
        "POSTGRES_PASSWORD=kept\nPSEUDONYMIZATION_ENCRYPTION_KEY=" + "a" * 64 + "\n"
        "LLM_PROVIDER=ollama\nOLLAMA_MODEL=phi3\nMINE=1\n"
    )
    old = installer.read_env(tmp_path / ".env")
    env = installer.write_env(tmp_path, installer.settings(True, False, old))
    assert env["ENVIRONMENT"] == "development"
    assert "APP_VERSION" not in env
    assert env["POSTGRES_PASSWORD"] == "kept"
    assert env["PSEUDONYMIZATION_ENCRYPTION_KEY"] == "a" * 64
    assert (env["OLLAMA_MODEL"], env["MINE"]) == ("phi3", "1")
    assert env["COMPOSE_PROFILES"] == "ollama"


def test_the_example_file_gets_real_secrets(installer, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text((ROOT / ".env.example").read_text("utf-8"))
    old = installer.read_env(tmp_path / ".env")
    env = installer.write_env(tmp_path, installer.settings(True, False, old))
    for key in ("POSTGRES_PASSWORD", "JWT_SECRET", "PSEUDONYMIZATION_ENCRYPTION_KEY"):
        assert not installer.PLACEHOLDER.match(env[key]), key


def test_ollama_address_has_one_meaning(monkeypatch: pytest.MonkeyPatch) -> None:
    """The production file called it OLLAMA_BASE_URL, and the backend did not read that."""
    from app.core.config import Settings

    monkeypatch.setenv("PSEUDONYMIZATION_ENCRYPTION_KEY", "a" * 64)
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    assert Settings().ollama_base_url == "http://ollama:11434"
