# BioResearch Assistant — Installations- und Betriebshandbuch

Kurzanleitung für IT-Betrieb und Forschungs-IT. Technische Details: [GitHub Releases](https://github.com/SynapticFour/bioresearch-assistant/releases).

---

## Voraussetzungen

- Linux-Server mit **Docker** und **Docker Compose v2**
- Freie Ports: **8000** (API), **3000** (Weboberfläche), **11434** (Ollama, intern)
- RAM is an estimate, not a measurement from this tree: about **24 GB** when Ollama and the backend run together (Compose caps Ollama at 16 GB and the backend at 4 GB). Postgres and the frontend are extra. A backend RSS after image start was not measured.
- Ollama is the Compose profile `ollama`. `docker compose -f docker-compose.prod.yml up` does not start it. `LLM_PROVIDER=anthropic` or `openai_compatible` boots the API without that container. `./install.sh --prod` adds `--profile ollama` unless `LLM_PROVIDER` is one of those two. `GET /api/v1/health` stays `healthy` when the model server is absent; `features.llm_summaries` is then false unless an Anthropic key is usable.
- `.env` mit **`BRA_VERSION`** (Release-Tag, z. B. `v0.2.25`) — **Pflicht**; `./install.sh --prod` bricht ohne diese Variable ab (kein `:latest`).

---

## 1. Standard-Installation (Online)

1. Release von GitHub laden oder Repository klonen.
2. `cp .env.example .env` und dort eintragen:
   - `BRA_VERSION=vX.Y.Z`
   - `DB_PASSWORD` (`openssl rand -hex 24`)
   - `PSEUDONYMIZATION_ENCRYPTION_KEY` (`openssl rand -hex 32`); diesen Schlüssel getrennt sichern, ohne ihn lassen sich Pseudonyme nicht mehr auflösen
   - `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_REDIRECT_URI`: die Anmeldung Ihres Hauses; ohne sie startet die Produktion nicht
   - `FRONTEND_BASE_URL` und `CORS_ORIGINS`: die Adresse, die Ihre Nutzer öffnen
3. `./install.sh --prod` ausführen. Fehlt ein Wert, nennt das Skript ihn und startet nichts.
4. Davor gehört ein Reverse-Proxy mit TLS auf Port 3000; die Oberfläche gibt `/api` und `/ga4gh` selbst an das Backend weiter.

Der Installer:

- lädt die Docker-Images der gewählten Version,
- führt **Datenbank-Migrationen** aus (`alembic upgrade head`),
- startet den Stack,
- lädt **Ollama-Modelle** beim ersten Start (Internet nötig, typisch **5–20 Minuten** pro Modell; Standard: `mistral`, konfigurierbar über `OLLAMA_MODEL` / `OLLAMA_MODELS` in `.env`).

**Prüfen:** `curl http://localhost:8000/api/v1/health` → OK. Weboberfläche: `http://localhost:3000`.

**Entwickler-/Lab-Setup (interaktiv):** `./install.sh` ohne `--prod` startet das ganze System auf einem Rechner, ohne Anmeldung ([INSTALL.md](INSTALL.md)).

---

## 2. Air-Gap-Installation (zwei Bundles)

Für isolierte Netze gibt es **zwei getrennte Downloads**:

| Bundle | Inhalt | Größe |
|--------|--------|-------|
| **`bra-offline-<version>.tar.gz`** | App-Images (Backend, Frontend, Postgres, Ollama-Server) | mittel |
| **`models-bundle-<version>.tar.gz`** (optional) | LLM-Gewichte für Ollama | groß ( mehrere GB) |

### Schritte

1. Beide Artefakte (falls LLM offline nötig) laden und mit **`SHA256SUMS.txt`** prüfen.
2. App-Bundle entpacken, `./import.sh` ausführen (lädt Images; erkennt automatisch `models-bundle-*.tar.gz` im gleichen Ordner).
3. `.env` prüfen (`BRA_VERSION` ist im Bundle vorausgefüllt), Passwörter anpassen.
4. `./install.sh --offline` ausführen.

**Ohne Models-Bundle:** Nach dem Start sind **keine** LLM-Antworten verfügbar, bis Modelle geladen wurden — entweder `./install.sh --prod` mit Internet oder separates Models-Bundle importieren.

Models-Bundle manuell erzeugen (Betreiber): `./scripts/export_models_bundle.sh --version vX.Y.Z`

---

## Update & Rollback

**Update:** `BRA_VERSION` in `.env` ändern → `./install.sh --prod`.

**Rollback:** Vorherige `BRA_VERSION` setzen → `./install.sh --prod` (oder `./install.sh --offline` mit altem Bundle).

Details: `docs/deployment/UPDATE-SOP.md`.

---

**Support:** contact@synapticfour.com
