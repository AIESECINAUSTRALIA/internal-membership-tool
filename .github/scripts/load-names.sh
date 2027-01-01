#!/usr/bin/env bash
#
# Used by deploy-dev.yml. Prints the names it needs from infra/env.sh as NAME=value lines, so
# each name is written down in one place. None of them is a secret.

set -euo pipefail

# shellcheck source=infra/env.sh
source "$(dirname "$0")/../../infra/env.sh"

for name in REGION DEV_PROJECT API_IMAGE API_SERVICE DEV_MIGRATE_JOB DEV_DEPLOY_ACCOUNT; do
  echo "${name}=${!name}"
done
echo "WIF_PROVIDER_NAME=projects/${PROD_PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL}/providers/${WIF_PROVIDER}"
