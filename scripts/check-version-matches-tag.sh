#!/usr/bin/env bash
# SPDX-License-Identifier: Apache-2.0
# The two places that hold the version have to agree, and to be the number in the tag.
#
#   scripts/check-version-matches-tag.sh            # the two places against each other
#   scripts/check-version-matches-tag.sh v0.2.22    # and against a tag
set -euo pipefail
cd "$(dirname "$0")/.."

code="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' backend/app/__init__.py)"
package="$(sed -n '/^\[project\]/,/^\[/p' backend/pyproject.toml | sed -n 's/^version = "\(.*\)"$/\1/p' | head -1)"

if [ -z "$code" ] || [ -z "$package" ]; then
  echo "check-version: WRONG found no version (code '${code}', package '${package}')" >&2
  exit 1
fi
if [ "$code" != "$package" ]; then
  echo "check-version: WRONG backend/app/__init__.py says ${code}, backend/pyproject.toml ${package}" >&2
  exit 1
fi
if [ -n "${1:-}" ] && [ "v${code}" != "$1" ]; then
  echo "check-version: WRONG tag $1, but the code says ${code}" >&2
  exit 1
fi
if [ -n "${1:-}" ]; then
  echo "check-version: ok code, package and tag say ${code}"
else
  echo "check-version: ok code and package both say ${code}; no tag was given to compare with"
fi
