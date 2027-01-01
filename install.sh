#!/usr/bin/env bash
# BioResearch Assistant — Install wrapper (Compose prod path + install.py).
set -euo pipefail
cd "$(dirname "$0")"

COMPOSE_FILE="docker-compose.prod.yml"

load_env() {
  # Read, not executed: a value with a space is no command.
  local line key value
  [ -f .env ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    [[ "$line" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]] || continue
    key="${line%%=*}"
    value="${line#*=}"
    case "$value" in
      \"*) value="${value#\"}"; value="${value%%\"*}" ;;
      \'*) value="${value#\'}"; value="${value%%\'*}" ;;
      *) value="$(printf '%s' "$value" | sed 's/[[:space:]]#.*$//; s/[[:space:]]*$//')" ;;
    esac
    export "$key=$value"
  done < .env
}

# Everything the production stack refuses to start without, in one message.
require_prod_settings() {
  local missing=()
  [[ -n "${BRA_VERSION:-}" ]] || missing+=("BRA_VERSION                      z. B. v0.2.23")
  [[ -n "${DB_PASSWORD:-}" ]] || missing+=("DB_PASSWORD                      openssl rand -hex 24")
  [[ "${PSEUDONYMIZATION_ENCRYPTION_KEY:-}" =~ ^[0-9a-fA-F]{64}$ ]] ||
    missing+=("PSEUDONYMIZATION_ENCRYPTION_KEY  openssl rand -hex 32")
  [[ -n "${OIDC_ISSUER:-}" ]] || missing+=("OIDC_ISSUER                      Adresse des Identity Providers")
  [[ -n "${OIDC_CLIENT_ID:-}" ]] || missing+=("OIDC_CLIENT_ID                   Client-ID beim Identity Provider")
  if [[ ${#missing[@]} -gt 0 ]]; then
    echo "ERROR: In .env fehlt (Vorlage: cp .env.example .env):" >&2
    printf '  %s\n' "${missing[@]}" >&2
    echo "Ohne Anmeldung, nur zum Ausprobieren auf diesem Rechner: ./install.sh" >&2
    exit 1
  fi
}

# ollama is a Compose profile. auto and ollama start it. anthropic and
# openai_compatible boot the API without that container.
compose_cmd() {
  local provider
  provider="$(printf '%s' "${LLM_PROVIDER:-ollama}" | tr '[:upper:]' '[:lower:]')"
  if [ "$provider" = "anthropic" ] || [ "$provider" = "openai_compatible" ]; then
    docker compose -f "$COMPOSE_FILE" "$@"
  else
    docker compose -f "$COMPOSE_FILE" --profile ollama "$@"
  fi
}

prod_compose() {
  local offline="${1:-0}"
  load_env
  require_prod_settings
  command -v docker >/dev/null || { echo "ERROR: Docker nicht gefunden."; exit 1; }
  local provider
  provider="$(printf '%s' "${LLM_PROVIDER:-ollama}" | tr '[:upper:]' '[:lower:]')"

  if [ "$offline" = "1" ]; then
    compose_cmd up -d postgres
    compose_cmd run --rm backend alembic upgrade head
    compose_cmd up -d --pull never
  else
    compose_cmd pull
    compose_cmd run --rm backend alembic upgrade head
    compose_cmd up -d
  fi

  if [ "$provider" = "anthropic" ] || [ "$provider" = "openai_compatible" ]; then
    echo "[bra] LLM_PROVIDER=${provider}: Ollama container not started."
  else
    models="${OLLAMA_MODELS:-${OLLAMA_MODEL:-mistral}}"
    echo "[bra] Ollama-Modelle laden (Internet nötig, ca. 5–20 Min. je Modell): ${models}"
    for m in $(echo "$models" | tr ',' ' '); do
      if compose_cmd exec -T ollama ollama list 2>/dev/null | grep -q "${m%%:*}"; then
        echo "[bra] Modell bereits vorhanden: $m"
        continue
      fi
      [ -n "$m" ] && compose_cmd exec -T ollama ollama pull "$m" || true
    done
  fi

  for i in $(seq 1 24); do
    curl -sf "http://localhost:8000/api/v1/health" >/dev/null && break
    [ "$i" -eq 24 ] && { echo "ERROR: Die API antwortet nicht. Mehr dazu: docker compose -f $COMPOSE_FILE logs backend"; exit 1; }
    sleep 5
  done
  echo "[bra] Bereit: http://localhost:3000  (API: http://localhost:8000/api/v1/health)"
}

case "${1:-}" in
  --prod) prod_compose 0 ;;
  --offline) prod_compose 1 ;;
  start|stop|destroy)
    command -v python3 >/dev/null || { echo "ERROR: Python 3 fehlt."; exit 1; }
    exec python3 install.py "$@"
    ;;
  *)
    command -v python3 >/dev/null || { echo "ERROR: Python 3 fehlt."; exit 1; }
    exec python3 install.py "$@"
    ;;
esac
