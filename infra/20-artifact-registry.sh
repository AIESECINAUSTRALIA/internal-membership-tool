#!/usr/bin/env bash
#
# infra/20-artifact-registry.sh — where the backend's Docker images are kept.
#
# WHAT IT DOES
#   1. Creates one image repository in the prod project. dev uses it too, so the exact image
#      tested on dev is the one prod runs later.
#   2. Sets a clean-up rule, so old images don't pile up and cost money: keep the newest 15
#      and every release (tags starting with "v"), and delete the rest after a week.
#
# SAFE TO RE-RUN
#   Yes. It creates the repository only if it's missing, and sets the rule again.
#
# WHO CAN RUN IT
#   The Tech Lead, signed in as hello@aiesecaustralia.org:
#       bash infra/20-artifact-registry.sh
#
# CHECKING IT WORKED
#   gcloud artifacts repositories describe membership-tool \
#     --project=aiesec-au-mt-prod --location=australia-southeast1
#   shows cleanupPolicies. The repository is empty until the first deploy.

set -euo pipefail

# shellcheck source=infra/env.sh
source "$(dirname "$0")/env.sh"
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"

check_account

step "1. Image repository '${IMAGE_REPO}'"
gcloud services enable artifactregistry.googleapis.com --project="${PROD_PROJECT}"

if gcloud artifacts repositories describe "${IMAGE_REPO}" \
  --project="${PROD_PROJECT}" --location="${REGION}" >/dev/null 2>&1; then
  echo "    exists"
else
  gcloud artifacts repositories create "${IMAGE_REPO}" \
    --project="${PROD_PROJECT}" \
    --location="${REGION}" \
    --repository-format=docker \
    --description="Membership tool backend images (dev and prod)"
fi

step "2. Clean-up rule"
# A "Keep" rule always wins over a "Delete" rule.
POLICY_FILE="$(mktemp)"
trap 'rm -f "${POLICY_FILE}"' EXIT
cat >"${POLICY_FILE}" <<'JSON'
[
  {
    "name": "keep-newest",
    "action": { "type": "Keep" },
    "mostRecentVersions": { "keepCount": 15 }
  },
  {
    "name": "keep-releases",
    "action": { "type": "Keep" },
    "condition": { "tagState": "tagged", "tagPrefixes": ["v"] }
  },
  {
    "name": "delete-the-rest",
    "action": { "type": "Delete" },
    "condition": { "tagState": "any", "olderThan": "7d" }
  }
]
JSON
gcloud artifacts repositories set-cleanup-policies "${IMAGE_REPO}" \
  --project="${PROD_PROJECT}" --location="${REGION}" \
  --policy="${POLICY_FILE}" --no-dry-run --quiet >/dev/null
echo "    set"

echo
echo "Done. Next: bash infra/30-secrets.sh"
