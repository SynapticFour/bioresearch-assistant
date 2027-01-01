#!/usr/bin/env python3
"""
BioResearch Assistant — lokaler Installer (Synaptic Four)

Startet das vollständige System auf diesem Rechner mit docker-compose.full.yml:
PostgreSQL mit pgvector, Ferrum (DRS und WES, darin BLAST und Nextflow), Backend,
Oberfläche und auf Wunsch Ollama als lokales Sprachmodell. Ohne Anmeldung, nur auf
diesem Rechner erreichbar. Für mehrere Nutzer: ./install.sh --prod.

  python3 install.py                 # fragt nach und installiert
  python3 install.py --unattended    # ohne Fragen, mit den Vorgaben
  python3 install.py --minimal       # ohne lokales Sprachmodell
  python3 install.py start           # starten; beim ersten Mal wie --unattended
  python3 install.py stop            # stoppen, Daten bleiben
  python3 install.py destroy         # stoppen und alle Daten löschen
  python3 install.py --install-dir /opt/bioresearch
"""

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

COMPOSE_FILE = "docker-compose.full.yml"
REPOSITORY = "https://github.com/SynapticFour/bioresearch-assistant.git"
HERE = Path(__file__).resolve().parent
MODELS = [
    ("mistral", "7B, robust, ~4.4 GB"),
    ("llama3.2:3b", "3B, für 8 GB RAM, ~2.0 GB"),
    ("gemma3:4b", "Google, ~3.3 GB"),
    ("qwen2.5:7b", "Alibaba, ~4.7 GB"),
    ("deepseek-r1:8b", "Reasoning, ~5.2 GB"),
    ("phi3", "3.8B, schnell, ~2.3 GB"),
    ("gpt-oss:20b", "OpenAI open-weight, ~14 GB"),
    ("qwen2.5:32b", "für GPU-Server, ~20 GB"),
    ("deepseek-r1:70b", "für GPU-Server, ~43 GB"),
    ("gpt-oss:120b", "für GPU-Server, ~65 GB"),
]
# Values of .env.example that are no values.
PLACEHOLDER = re.compile(r"^(DEIN_|MINDESTENS_|64_HEX_|sk-ant-\.\.\.)")


def _color(code: str, mark: str, msg: str, out=None) -> None:
    print(f"\033[{code}m  {mark} {msg}\033[0m", file=out or sys.stdout, flush=True)


def ok(msg: str) -> None:
    _color("92", "✓", msg)


def info(msg: str) -> None:
    _color("94", "ℹ", msg)


def warn(msg: str) -> None:
    _color("93", "⚠", msg)


def die(msg: str) -> None:
    _color("91", "✗", msg, sys.stderr)
    sys.exit(1)


def step(msg: str) -> None:
    print(f"\n\033[1;94m▶ {msg}\033[0m", flush=True)


def compose(
    directory: Path, *args: str, quiet: bool = False, env: dict | None = None
) -> bool:
    """Run docker compose on the full stack. True if it succeeded."""
    result = subprocess.run(
        ["docker", "compose", "-f", COMPOSE_FILE, *args],
        cwd=directory,
        capture_output=quiet,
        env={**os.environ, **(env or {})},
    )
    return result.returncode == 0


def must(done: bool, msg: str, directory: Path) -> None:
    if not done:
        die(
            f"{msg}. Mehr dazu: cd {directory} && docker compose -f {COMPOSE_FILE} logs"
        )


# ── .env ──────────────────────────────────────────────


def read_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and not line.lstrip().startswith("#"):
                value = re.sub(r"\s+#.*$", "", value).strip()
                values[key.strip()] = value.strip("\"'")
    return values


def write_env(directory: Path, wanted: dict[str, str]) -> dict[str, str]:
    """Create .env or complete it. A value somebody has set is never replaced."""
    path = directory / ".env"
    old = read_env(path)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    if not lines:
        lines = [
            "# BioResearch Assistant: Einstellungen dieser Installation, von install.py angelegt.",
            "# Enthält Passwörter und Schlüssel. Nicht weitergeben, nicht in Git aufnehmen.",
            "# Ohne PSEUDONYMIZATION_ENCRYPTION_KEY lassen sich Pseudonyme nicht mehr auflösen.",
        ]
    # Written by installers up to v0.2.23: the backend refuses this pair, and the version
    # stayed behind after every update.
    drop = {"APP_VERSION"}
    if (
        old.get("ENVIRONMENT") == "production"
        and old.get("DEPLOYMENT") == "local"
        and not old.get("OIDC_ISSUER")
    ):
        drop.add("ENVIRONMENT")
    # Inside the containers, localhost is the container itself.
    if "localhost" in old.get("OLLAMA_URL", ""):
        drop.add("OLLAMA_URL")
    drop |= {k for k, v in old.items() if k in wanted and PLACEHOLDER.match(v)}
    lines = [line for line in lines if line.partition("=")[0].strip() not in drop]
    for key, value in wanted.items():
        if key not in old or key in drop:
            lines.append(f'{key}="{value}"' if " " in value else f"{key}={value}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return read_env(path)


def settings(unattended: bool, minimal: bool, old: dict[str, str]) -> dict[str, str]:
    """What .env has to contain. Asks only for what is not there yet."""

    def ask(key: str, prompt: str, default: str) -> str:
        if unattended or key in old:
            return old.get(key, default)
        return input(f"  {prompt} [{default}]: ").strip() or default

    values = {
        "ENVIRONMENT": "development",
        "DEPLOYMENT": "local",
        "INSTITUTION": ask("INSTITUTION", "Name der Institution", "Meine Institution"),
        "POSTGRES_PASSWORD": secrets.token_urlsafe(32),
        "JWT_SECRET": secrets.token_urlsafe(64),
        "PSEUDONYMIZATION_ENCRYPTION_KEY": secrets.token_hex(32),
        "FRONTEND_PORT": ask("FRONTEND_PORT", "Port der Oberfläche", "3000"),
        "BACKEND_PORT": ask("BACKEND_PORT", "Port der API", "8000"),
        "DB_PORT": ask("DB_PORT", "Port der Datenbank", "5432"),
        "ISOLATION_MODE": ask(
            "ISOLATION_MODE", "Wer sieht wessen Daten: user, team oder open", "user"
        ),
        "DEPSEUDO_ACCESS": ask(
            "DEPSEUDO_ACCESS",
            "Wer darf Pseudonyme auflösen: owner, team oder admin",
            "owner",
        ),
        # Nobody signs in here, so Ferrum has to accept requests without a token.
        # Only the backend reaches it.
        "FERRUM_DRS_REQUIRE_AUTH": "true" if old.get("OIDC_ISSUER") else "false",
    }
    if "LLM_PROVIDER" in old and "COMPOSE_PROFILES" not in old:
        local = old["LLM_PROVIDER"] in ("ollama", "auto")
    else:
        local = not minimal and (
            unattended
            or "LLM_PROVIDER" in old
            or input("  Lokales Sprachmodell (Ollama) mitinstallieren? [J/n]: ")
            .strip()
            .lower()
            not in ("n", "nein")
        )
    values["LLM_PROVIDER"] = "ollama" if local else "auto"
    values["COMPOSE_PROFILES"] = "ollama" if local else ""
    values["OLLAMA_MODEL"] = os.environ.get("OLLAMA_MODEL", "mistral")
    if local and not unattended and "OLLAMA_MODEL" not in old:
        print("  Modelle:")
        for i, (name, text) in enumerate(MODELS, 1):
            print(f"  {i:2}) {name:16} {text}")
        choice = input("  Nummer oder eigener Modellname [1]: ").strip() or "1"
        number = int(choice) if choice.isdigit() else 0
        values["OLLAMA_MODEL"] = (
            MODELS[number - 1][0] if 1 <= number <= len(MODELS) else choice
        )
    if not local and not unattended and not old.get("ANTHROPIC_API_KEY"):
        key = input(
            "  Anthropic API Key, leer = ohne Sprachmodell (Texte gehen an Anthropic): "
        )
        if key.strip():
            values["ANTHROPIC_API_KEY"] = key.strip()
    return values


# ── Voraussetzungen ───────────────────────────────────


def check_prerequisites(directory: Path) -> None:
    step("Prüfe Voraussetzungen")
    if sys.version_info < (3, 11):
        die(f"Python 3.11 oder neuer nötig, hier läuft {sys.version.split()[0]}")
    if not shutil.which("docker"):
        die("Docker fehlt: https://docs.docker.com/get-docker/")
    if subprocess.run(["docker", "info"], capture_output=True).returncode:
        die("Docker ist installiert, antwortet aber nicht. Bitte starten.")
    if subprocess.run(["docker", "compose", "version"], capture_output=True).returncode:
        die("Docker Compose v2 fehlt (docker compose)")
    parent = next(p for p in [directory, *directory.parents] if p.exists())
    free = shutil.disk_usage(parent).free / 1024**3
    if free < 10:
        die(f"Nur {free:.0f} GB frei, mindestens 10 GB nötig")
    ok(f"Docker läuft, {free:.0f} GB frei")
    if free < 20:
        warn("Mit Sprachmodell sind 20 GB freier Platz besser")


def ensure_source(directory: Path) -> None:
    """The program itself: this checkout, or a fresh clone in the chosen folder."""
    if not (directory / "backend").exists():
        step("Lade BioResearch Assistant herunter")
        directory.parent.mkdir(parents=True, exist_ok=True)
        if subprocess.run(["git", "clone", REPOSITORY, str(directory)]).returncode:
            die("git clone ist fehlgeschlagen")
    path = directory / COMPOSE_FILE
    if not path.exists() or "Generiert von install.py" in path.read_text("utf-8"):
        # Up to v0.2.23 the installer wrote its own file here, without Ferrum.
        if subprocess.run(
            ["git", "checkout", "--", COMPOSE_FILE], cwd=directory
        ).returncode:
            die(
                f"{path} stammt von einem alten Installer. Bitte durch die Datei aus dem Repository ersetzen"
            )
        ok(f"{COMPOSE_FILE} auf den Stand des Repositorys gebracht")


# ── Start ─────────────────────────────────────────────


def password_fits(directory: Path, password: str) -> bool:
    """The password is fixed when the volume is created; .env may be newer than that.

    `-h db` matters: over the socket and localhost PostgreSQL asks for no password.
    """
    return compose(
        directory,
        *("exec", "-T", "-e", "PGPASSWORD", "db"),
        *("psql", "-h", "db", "-U", "bioresearch", "-c", "SELECT 1"),
        quiet=True,
        env={"PGPASSWORD": password},
    )


def wait_for_backend(port: str, seconds: int = 180) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            url = f"http://localhost:{port}/api/v1/health"
            with urllib.request.urlopen(url, timeout=5) as answer:
                if json.load(answer).get("status") == "healthy":
                    return True
        except (urllib.error.URLError, OSError, ValueError):
            pass
        time.sleep(3)
    return False


def up(directory: Path, build: bool) -> None:
    env = read_env(directory / ".env")
    if build:
        step("Baue Ferrum, Backend und Oberfläche (beim ersten Mal 10 bis 20 Minuten)")
        must(
            compose(directory, "build"), "Der Bau der Images ist fehlgeschlagen", directory
        )
    step("Starte")
    must(
        compose(directory, "up", "-d", "--wait", "db"),
        "Die Datenbank startet nicht",
        directory,
    )
    if not password_fits(directory, env.get("POSTGRES_PASSWORD", "")):
        die(
            "Die vorhandene Datenbank hat ein anderes Passwort als POSTGRES_PASSWORD in "
            f"{directory / '.env'}.\n    Entweder das alte Passwort dort eintragen, oder mit "
            "`python3 install.py destroy` alle Daten löschen und neu beginnen."
        )
    # The tables first: the backend expects them.
    must(
        compose(
            directory,
            *("exec", "-T", "db", "psql", "-U", "bioresearch"),
            *("-c", "CREATE EXTENSION IF NOT EXISTS vector;"),
            quiet=True,
        ),
        "pgvector lässt sich nicht einschalten",
        directory,
    )
    must(
        compose(
            directory, "run", "--rm", "--no-deps", "backend", "alembic", "upgrade", "head"
        ),
        "Die Datenbank-Migration ist fehlgeschlagen",
        directory,
    )
    must(compose(directory, "up", "-d"), "Der Start ist fehlgeschlagen", directory)
    port = env.get("BACKEND_PORT", "8000")
    info("Warte auf die API…")
    must(wait_for_backend(port), "Die API antwortet nicht", directory)
    ok(f"Oberfläche:  http://localhost:{env.get('FRONTEND_PORT', '3000')}")
    ok(f"API:         http://localhost:{port}/docs")
    if "ollama" in env.get("COMPOSE_PROFILES", ""):
        pull_model(directory, env.get("OLLAMA_MODEL", "mistral"))


def pull_model(directory: Path, model: str) -> None:
    if compose(directory, "exec", "-T", "ollama", "ollama", "show", model, quiet=True):
        ok(f"Sprachmodell {model} ist da")
        return
    info(f"Lade Sprachmodell {model}. Alles andere ist schon benutzbar.")
    if compose(directory, "exec", "-T", "ollama", "ollama", "pull", model):
        ok(f"Sprachmodell {model} ist da")
    else:
        warn(
            f"Das Sprachmodell fehlt noch. Später: docker compose -f {COMPOSE_FILE} "
            f"exec ollama ollama pull {model}"
        )


# ── Befehle ───────────────────────────────────────────

SCRIPTS = {
    "start.sh": "python3 install.py start",
    "stop.sh": "python3 install.py stop",
    "destroy.sh": "python3 install.py destroy",
    "restart.sh": "python3 install.py stop\npython3 install.py start",
    "update.sh": "git pull --ff-only\npython3 install.py --unattended --install-dir .",
    "logs.sh": f'docker compose -f {COMPOSE_FILE} logs --follow --tail=100 "$@"',
    "status.sh": f"docker compose -f {COMPOSE_FILE} ps",
    "backup.sh": (
        'dir="backups/$(date +%Y%m%d_%H%M%S)"\numask 077\nmkdir -p "$dir"\n'
        "# Both databases, Ferrum's files and the settings with the pseudonymisation key.\n"
        "for db in bioresearch ferrum; do\n"
        f"  docker compose -f {COMPOSE_FILE} exec -T db "
        'pg_dump -U bioresearch "$db" > "$dir/$db.sql"\ndone\n'
        f"docker compose -f {COMPOSE_FILE} cp ferrum:/data/objects \"$dir/objects\"\n"
        'cp .env "$dir/env"\necho "Sicherung: $dir"'
    ),
    "reset_db.sh": 'exec bash scripts/reset_db.sh "$@"',
}


def write_scripts(directory: Path) -> None:
    for name, body in SCRIPTS.items():
        path = directory / name
        path.write_text(
            f'#!/usr/bin/env bash\n# Von install.py angelegt.\nset -euo pipefail\ncd "$(dirname "$0")"\n{body}\n',
            encoding="utf-8",
        )
        path.chmod(0o755)
    for name in ("start", "stop"):
        (directory / f"{name}.bat").write_text(
            f'@echo off\r\ncd /d "%~dp0"\r\npython install.py {name}\r\npause\r\n',
            encoding="utf-8",
        )


def install(directory: Path, unattended: bool, minimal: bool) -> None:
    check_prerequisites(directory)
    ensure_source(directory)
    step("Einstellungen")
    old = read_env(directory / ".env")
    if old:
        info("Vorhandene .env bleibt, ergänzt wird nur, was fehlt.")
    write_env(directory, settings(unattended, minimal, old))
    write_scripts(directory)
    up(directory, build=True)
    ok(f"Fertig. Einstellungen und Schlüssel: {directory / '.env'} (bitte sichern)")
    info("Ohne Anmeldung, nur auf diesem Rechner. Mehrere Nutzer: ./install.sh --prod")


def start(directory: Path) -> None:
    if not read_env(directory / ".env").get("POSTGRES_PASSWORD"):
        info("Erster Start: installiere mit den Vorgaben")
        install(directory, unattended=True, minimal=False)
        return
    ensure_source(directory)
    write_env(directory, settings(True, False, read_env(directory / ".env")))
    up(directory, build=False)


def main() -> None:
    parser = argparse.ArgumentParser(description="BioResearch Assistant installieren")
    parser.add_argument(
        "command",
        nargs="?",
        default="install",
        choices=["install", "start", "stop", "destroy"],
    )
    parser.add_argument("--minimal", action="store_true", help="ohne Sprachmodell")
    parser.add_argument("--unattended", action="store_true", help="ohne Fragen")
    parser.add_argument("--install-dir", type=Path, help="Vorgabe: dieser Ordner")
    args = parser.parse_args()
    directory = (args.install_dir or HERE).expanduser().resolve()

    if args.command == "install":
        install(directory, args.unattended, args.minimal)
        return
    if not (directory / COMPOSE_FILE).exists():
        die(f"Keine Installation in {directory}")
    if args.command == "start":
        start(directory)
    elif args.command == "stop":
        # Every profile, or a model server that was switched off later would stay.
        must(
            compose(directory, "--profile", "*", "down", "--remove-orphans"),
            "Stoppen ist fehlgeschlagen",
            directory,
        )
        ok("Gestoppt, die Daten bleiben.")
    else:
        must(
            compose(directory, "--profile", "*", "down", "-v", "--remove-orphans"),
            "Entfernen ist fehlgeschlagen",
            directory,
        )
        ok("Container und Daten entfernt. Neu beginnen: python3 install.py start")


if __name__ == "__main__":
    main()
