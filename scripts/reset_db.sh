#!/bin/bash
# ─────────────────────────────────────────────────────
# reset_db.sh — Reset database to match current .env
#
# Use when: DB password mismatch after new install
# Effect:   Drops DB volume, recreates DB, runs
#           migrations, optionally seeds demo data
#
# Usage:
#   bash scripts/reset_db.sh           (or ./reset_db.sh after an installation)
#   bash scripts/reset_db.sh --seed
# ─────────────────────────────────────────────────────

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
SEED=false
for arg in "$@"; do
  [[ "$arg" == "--seed" ]] && SEED=true
done

COMPOSE="docker compose -f docker-compose.full.yml"
ENV_FILE=".env"

echo "🔄 BioResearch Assistant — DB Reset"
echo ""

# Prüfe ob .env existiert
if [ ! -f "$ENV_FILE" ]; then
  echo "❌ .env nicht gefunden!"
  echo "   Bitte zuerst python install.py ausführen."
  exit 1
fi

# Lese Passwort aus .env
if ! grep -q '^POSTGRES_PASSWORD=.' "$ENV_FILE"; then
  echo "❌ POSTGRES_PASSWORD nicht in .env gefunden!"
  exit 1
fi
# Warnung
echo ""
echo "⚠️  WARNUNG: Alle Datenbankdaten gehen verloren!"
echo "   Auch die von Ferrum: Dateien bleiben im Volume, sind aber nicht mehr verzeichnet."
echo ""
read -p "Fortfahren? [j/N]: " confirm
[[ "$confirm" != "j" ]] && echo "Abgebrochen." && exit 0

# The volume carries the name of the project, so ask the container for it.
echo ""
echo "⏹  Stoppe..."
$COMPOSE create db >/dev/null 2>&1 || true
VOLUME=$(docker inspect "$($COMPOSE ps -aq db)" --format \
  '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Name}}{{end}}{{end}}')
$COMPOSE down
docker volume rm "$VOLUME" >/dev/null
echo "✓ Volume $VOLUME gelöscht"

python3 install.py start

# Demo Daten
if [ "$SEED" = true ]; then
  echo "🌱 Lade Demo-Daten..."
  $COMPOSE exec -T backend \
    python scripts/seed_demo_data.py
  echo "✓ Demo-Daten geladen"
fi

echo ""
echo "✅ DB Reset abgeschlossen!"
echo ""
echo "Tipp: Embeddings neu generieren:"
echo "  curl -X POST http://localhost:$(sed -n 's/^BACKEND_PORT=//p' .env)/api/v1/library/reembed-all"
