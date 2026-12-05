#!/usr/bin/env bash
# The full backend and the frontend were published while their GHCR packages
# were private. A new package on this public repo is public. An existing
# package keeps the visibility it was created with. Customers and the demo
# host pull anonymously, so these three packages have to be public.
set -euo pipefail

if [[ -z "${GH_TOKEN:-}" ]]; then
  echo "make-packages-public: GH_TOKEN is required" >&2
  exit 1
fi

names=(
  bioresearch-assistant-backend
  bioresearch-assistant-frontend
  bioresearch-assistant-demo
)

fail=0
for name in "${names[@]}"; do
  patched=0
  for path in \
    "/user/packages/container/${name}" \
    "/users/SynapticFour/packages/container/${name}"
  do
    if gh api --method PATCH \
      -H "Accept: application/vnd.github+json" \
      "$path" \
      -f visibility=public \
      --silent
    then
      echo "make-packages-public: ${name} public via ${path}"
      patched=1
      break
    fi
    echo "make-packages-public: PATCH ${path} did not succeed" >&2
  done
  if [[ "$patched" -ne 1 ]]; then
    fail=1
  fi
done

exit "$fail"
