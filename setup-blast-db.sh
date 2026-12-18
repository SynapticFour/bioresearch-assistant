#!/bin/bash
set -e

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

echo "╔═══════════════════════════════════════════════╗"
echo "║   BLAST Datenbank Setup — Synaptic Four      ║"
echo "╚═══════════════════════════════════════════════╝"
echo ""
echo -e "${YELLOW}⚠️  WARNUNG: Download ist sehr gross!${NC}"
echo ""
echo "Verfügbare Datenbanken:"
echo "  1) 16S_ribosomal_RNA  (~1 GB)   Für Tests empfohlen"
echo "  2) nt                 (~100 GB) Standard Nukleotid"
echo "  3) nr                 (~300 GB) Protein"
echo ""
read -rp "Wahl [1]: " choice
choice=${choice:-1}

case $choice in
  1) DB="16S_ribosomal_RNA" SIZE="~1 GB" ;;
  2) DB="nt" SIZE="~100 GB" ;;
  3) DB="nr" SIZE="~300 GB" ;;
  *) echo -e "${RED}Ungültige Wahl${NC}"; exit 1 ;;
esac

echo ""
echo -e "${YELLOW}▶ Lade $DB ($SIZE) herunter...${NC}"
echo "  Dies kann mehrere Stunden dauern."
echo ""

# Datenbanken liegen im Volume blast_data. Ferrum (BRAs WES, Service `ferrum`) liest es,
# BLAST läuft dort. Geladen wird mit dem NCBI-Container (Profil `tools`).
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.full.yml}"
docker compose -f "$COMPOSE_FILE" --profile tools run --rm --entrypoint bash blast -c "
    cd /blast/db &&
    update_blastdb.pl --decompress $DB &&
    echo 'Fertig!'
  "

echo ""
echo -e "${GREEN}✓ BLAST Datenbank bereit!${NC}"
echo "  Datenbank: $DB"
echo ""
echo "Datenbanken im Volume: GET /api/v1/blast/db-status"
echo "Andere Namen als nt/nr/…: BLAST_EXTRA_DATABASES=$DB in .env"
