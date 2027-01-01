#!/usr/bin/env bash
# What a customer does first, asked of a stack that runs. Used by ci.yml.
#   ci-first-start.sh first|again|production
set -euo pipefail
cd "$(dirname "$0")/.."
page=http://localhost:3000
api=http://localhost:8000/api/v1/drs
fail() { echo "FAIL: $*" >&2; exit 1; }
json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

if [ "$1" = production ]; then
  compute="$(sed -n 's/.*{BRA_COMPUTE_IMAGE:-\(.*\):\${BRA_VERSION:-\(v[0-9.]*\)}}.*/\1:\2/p' docker-compose.full.yml)"
  cp .env.example .env
  for s in BRA_VERSION=vci "DB_PASSWORD=$(openssl rand -hex 24)" \
    "PSEUDONYMIZATION_ENCRYPTION_KEY=$(openssl rand -hex 32)" \
    OIDC_ISSUER=https://idp.example.org OIDC_CLIENT_ID=bra "BRA_COMPUTE_IMAGE=$compute" LLM_PROVIDER=openai_compatible; do
    sed -i "/^${s%%=*}=/d" .env
    echo "$s" >>.env
  done
  docker pull -q "$compute"
  docker pull -q "$(sed -n 's/^ *image: \(.*pgvector.*\)/\1/p' docker-compose.prod.yml | head -1)"
  ./install.sh --offline
  curl -fsS "$page" | grep -qi "<html" || fail "no page"
  code="$(curl -s -o /dev/null -w '%{http_code}' "$page/api/v1/library/papers")"
  case "$code" in 401 | 403) ;; *) fail "production answers $code without a sign-in" ;; esac
  echo "production OK"
  exit 0
fi

curl -fsS "$page" | grep -qi "<html" || fail "no page"
curl -fsS "$page/api/v1/health" | json 'd["status"]' | grep -qx healthy || fail "the page does not reach the API"
# A file through BRA into Ferrum, larger than nginx allows by default.
if [ "$1" = first ]; then
  head -c 3000000 /dev/urandom >/tmp/probe.bin
  curl -fsS -F file=@/tmp/probe.bin "$page/api/v1/drs/ingest/file" | tee /tmp/probe.json
  json 'd["id"]' </tmp/probe.json >/tmp/probe.id
fi
curl -fsS "$api/objects/$(cat /tmp/probe.id)/stream" | cmp - /tmp/probe.bin || fail "the file came back different"
docker compose -f docker-compose.full.yml exec -T ollama ollama show "$OLLAMA_MODEL" >/dev/null || fail "no language model"
echo "$1 OK"
