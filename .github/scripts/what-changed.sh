#!/usr/bin/env bash
#
# Used by deploy-dev.yml. Prints which parts of the app changed since the last push:
#     backend=true
#     frontend=false
# A change to neither (only docs, for example) deploys nothing.
#
# Usage: what-changed.sh <the commit main was on before this push>
# Without a usable commit ("Run workflow", or rewritten history), says both changed.

set -euo pipefail

before="${1:-}"

if ! git cat-file -e "${before}^{commit}" 2>/dev/null; then
  echo "backend=true"
  echo "frontend=true"
  exit 0
fi

files="$(git diff --name-only "${before}" HEAD)"

changed() { # pattern
  if grep -qE "$1" <<<"${files}"; then echo true; else echo false; fi
}

# A change to how we deploy counts as both, so the change gets tried out.
deploy='^\.github/(workflows/deploy-dev\.yml|scripts/)'
echo "backend=$(changed "^backend/|^\.github/workflows/backend\.yml|${deploy}")"
echo "frontend=$(changed "^frontend/|^\.nvmrc|^\.github/workflows/frontend\.yml|${deploy}")"
