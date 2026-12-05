#!/bin/sh
# Demo image entry. Generates the pseudonymization key on the data volume
# when the operator did not pass one. Does not print the key.
set -eu
mkdir -p /data
if [ -z "${PSEUDONYMIZATION_ENCRYPTION_KEY:-}" ]; then
  if [ ! -f /data/pii.key ]; then
    python -c 'import secrets; open("/data/pii.key","w").write(secrets.token_hex(32))'
    chmod 600 /data/pii.key
  fi
  PSEUDONYMIZATION_ENCRYPTION_KEY="$(cat /data/pii.key)"
  export PSEUDONYMIZATION_ENCRYPTION_KEY
fi
exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
