# Installation — BioResearch Assistant

## Voraussetzungen

| Voraussetzung   | Minimum   | Empfohlen   |
|-----------------|-----------|-------------|
| Docker Desktop  | 24.x      | aktuell     |
| Python          | 3.11      | 3.12        |
| RAM             | 8 GB      | 16 GB (für Ollama; Compose-Limit, nicht gemessen) |
| Speicher        | 10 GB     | 30 GB       |
| Betriebssystem  | Windows 10, macOS 12, Ubuntu 20.04 | — |

## Schnellstart

> Deployment-Uebersicht fuer alle Wege (online/offline/cloud/k8s):
> `docs/deployment/README.md`

### macOS / Linux

```bash
git clone https://github.com/SynapticFour/bioresearch-assistant.git
cd bioresearch-assistant
./install.sh
```

### Windows

```bat
git clone https://github.com/SynapticFour/bioresearch-assistant.git
cd bioresearch-assistant
install.bat
```

### Ohne Fragen (für IT-Abteilungen)

```bash
./install.sh --unattended
```

Mit `--install-dir /opt/bioresearch` wird in einen anderen Ordner installiert, mit `--minimal` ohne lokales Sprachmodell.

Alle Ports sind nur auf diesem Rechner erreichbar, und niemand muss sich anmelden. Für mehrere Nutzer mit Anmeldung: `./install.sh --prod` ([Handbuch](customer-runbook.md)).

- Oberfläche: `http://localhost:3000`
- API: `http://localhost:8000`

Für die Entwicklung der Oberfläche mit Vite meist `5173`.

## Was wird installiert?

`install.py` startet `docker-compose.full.yml` aus diesem Repository und schreibt dazu die `.env`.

| Komponente | Docker Image | Beschreibung |
|---|---|---|
| PostgreSQL + pgvector | pgvector/pgvector:pg16 | Datenbank mit Vektorsuche |
| Ferrum | lokal gebaut, aus Ferrums Image | DRS und WES; BLAST und Nextflow laufen darin |
| Backend | lokal gebaut | FastAPI, Python 3.12 |
| Oberfläche | lokal gebaut | React + nginx |
| Ollama | ollama/ollama | Lokales Sprachmodell, abwählbar |

BLAST-Datenbanken lädt `./setup-blast-db.sh`.

## Danach

```bash
./start.sh        # starten
./stop.sh         # stoppen, Daten bleiben
./restart.sh      # neu starten
./update.sh       # neue Version holen, bauen, starten
./logs.sh         # Logs, auch ./logs.sh backend
./status.sh       # Zustand der Dienste
./backup.sh       # beide Datenbanken, Ferrums Dateien und .env nach backups/
./reset_db.sh     # Datenbank leeren, mit --seed samt Beispieldaten
./destroy.sh      # Container und alle Daten löschen
```

Die Sicherung enthält den Schlüssel der Pseudonymisierung. Ohne ihn lassen sich Pseudonyme nicht mehr auflösen, mit ihm kann es jeder: Sicherungen gehören an einen geschützten Ort.

## Konfiguration

Alle Einstellungen stehen in `.env`. Ein zweiter Lauf des Installers ergänzt, was fehlt, und ändert nichts Vorhandenes.

```bash
ISOLATION_MODE=user        # user, team; open nur zum Ausprobieren
DEPSEUDO_ACCESS=owner      # owner, team, admin
LLM_PROVIDER=ollama        # ollama, anthropic, auto, openai_compatible
OLLAMA_MODEL=mistral       # z. B. llama3.2:3b, gemma3:4b, qwen2.5:7b, gpt-oss:20b
COMPOSE_PROFILES=ollama    # leer = Ollama nicht starten
OLLAMA_URL=                # ein Ollama an anderer Stelle
FRONTEND_PORT=3000
BACKEND_PORT=8000
BIND_ADDRESS=127.0.0.1     # andere Adresse erst mit Anmeldung (OIDC)
```

GPU-Server mit OpenAI-kompatibler Adresse (SGLang): [TOOLS-SETUP.md](TOOLS-SETUP.md), Abschnitt „Lokales Inference“.

## DSGVO Hinweis

| Modus        | Datensouveränität |
|--------------|--------------------|
| Ollama (Standard) | Datenverarbeitung lokal im eigenen Setup |
| OpenAI-kompatibel (lokal, z. B. SGLang) | Datenverarbeitung im eigenen Setup (ohne Anthropic-Cloud) |
| Anthropic API     | ⚠️ Texte werden an Anthropic übertragen |

Für klinische Produktionsbetriebe wird in der Regel ein Betrieb mit
lokalem LLM (Ollama) ohne externe KI‑APIs empfohlen. Ob dies ausreicht,
um rechtliche Anforderungen (z. B. DSGVO, §393 SGB V) zu erfüllen,
muss durch die verantwortlichen Stellen geprüft werden.

## Beliebte LLMs: lokal installierbar?

Die folgende Übersicht trennt zwischen **Cloud-only Modellen** und
**offiziell lokal verfügbaren Open-Weight Varianten**:

- **OpenAI / ChatGPT**: klassische ChatGPT-Modelle sind Cloud-only, aber `gpt-oss` ist lokal installierbar.
- **Google Gemini**: Gemini ist Cloud-only, aber `Gemma` (open models) ist lokal installierbar.
- **Anthropic Claude**: Cloud/API-only.
- **DeepSeek**: DeepSeek-R1 ist lokal installierbar.
- **Meta Llama**: lokal installierbar.
- **Mistral**: mehrere Open-Modelle lokal installierbar.
- **Qwen (Alibaba)**: lokal installierbar.
- **Cohere**: einzelne Open-Weight Research-Releases sind lokal nutzbar, oft mit restriktiverer Lizenz.
- **xAI Grok**: Grok-1 wurde als Open-Weights veröffentlicht (sehr hardware-intensiv).

Für den Installer sind deshalb praxisnahe Ollama-Modelle als Direktauswahl hinterlegt:
`mistral`, `llama3.2:3b`, `gemma3:4b`, `qwen2.5:7b`, `deepseek-r1:8b`, `gpt-oss:20b`, `phi3`.

## Hardware-Profile im Installer

Der Installer fragt zusätzlich ein Hardware-Profil ab und zeigt passende Empfehlungen:

- **Laptop / klein (8-16 GB RAM)**: `llama3.2:3b`, `gemma3:4b`, `phi3`
- **Workstation (24-64 GB RAM)**: `mistral`, `qwen2.5:7b`, `deepseek-r1:8b`, `gpt-oss:20b`
- **Institut-Server (>=100 GB RAM, z. B. NVIDIA A100)**:
  `gpt-oss:120b`, `deepseek-r1:70b`, `qwen2.5:32b`, `qwen2.5:72b`

Hinweis: Große Modelle benötigen deutlich mehr VRAM/RAM und sind primär
für dedizierte GPU-Server gedacht.

## Ollama GPU Support

Für NVIDIA-GPUs eine Datei `docker-compose.gpu.yml` anlegen:

```yaml
services:
  ollama:
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]
```

```bash
docker compose -f docker-compose.full.yml -f docker-compose.gpu.yml up -d ollama
```

## Große Dateien (DRS)

Für genomische Dateien > 500MB: Datei direkt auf Server kopieren, dann Server-Pfad in der DRS-UI angeben.

```bash
scp /local/genome.bam server:/data/drs/
# Dann in UI: DRS → Pfad: /data/drs/genome.bam
```

## Troubleshooting

### Docker startet nicht

Docker Desktop öffnen und warten, bis es vollständig läuft.

### Port bereits belegt

In `.env` einen anderen Port eintragen (`FRONTEND_PORT`, `BACKEND_PORT`, `DB_PORT`) und neu starten, oder nachsehen, wer ihn benutzt:

```bash
sudo lsof -i :3000  # Wer nutzt Port 3000?
```

### Ollama Modell Download unterbrochen

```bash
./start.sh
docker compose -f docker-compose.full.yml exec ollama ollama pull mistral
```

### Logs anzeigen

```bash
./logs.sh            # Alle Services
./logs.sh backend    # Nur Backend
./logs.sh db         # Nur Datenbank
./logs.sh ollama     # Nur Ollama
```

### Komplette Neuinstallation

```bash
./destroy.sh
rm .env            # auch neue Schlüssel; alte Sicherungen brauchen die alten
python3 install.py
```
