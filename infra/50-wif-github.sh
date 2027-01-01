#!/usr/bin/env bash
#
# infra/50-wif-github.sh — lets GitHub deploy to dev, without any stored password or key.
#
# HOW IT WORKS ("Workload Identity Federation")
#   When a workflow runs, GitHub gives it a signed note saying which repository and branch
#   it's for. Google checks the note, and lends the workflow a deploy account for an hour.
#   There's no key to leak or renew.
#
# WHAT IT DOES
#   1. Turns on the Google Cloud services it needs.
#   2. Tells Google to trust notes from GitHub, for our repository only.
#   3. Creates the account that deploys dev.
#   4. Gives it what a deploy needs on dev. On prod it can only add images.
#   5. Lets our `main` branch use it, and nothing else: no other branch, and no pull request.
#      This matters because the repository is public.
#
# SAFE TO RE-RUN
#   Yes. It creates what's missing and grants the same roles again.
#
# WHO CAN RUN IT
#   The Tech Lead, signed in as hello@aiesecaustralia.org, after 20- and 40-:
#       bash infra/50-wif-github.sh
#
# CHECKING IT WORKED
#   The "deploy-dev" workflow gets past its "Sign in to Google Cloud" step.
#   Nothing needs adding to GitHub's settings: the workflow reads names from infra/env.sh.

set -euo pipefail

# shellcheck source=infra/env.sh
source "$(dirname "$0")/env.sh"
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"

check_account

# The workflow relies on this number, so make sure it's right.
[[ "$(gcloud projects describe "${PROD_PROJECT}" --format='value(projectNumber)')" == "${PROD_PROJECT_NUMBER}" ]] ||
  fail "PROD_PROJECT_NUMBER in infra/env.sh doesn't match ${PROD_PROJECT}."

step "1. Turn on services"
gcloud services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com \
  --project="${PROD_PROJECT}"
gcloud services enable iamcredentials.googleapis.com firebasehosting.googleapis.com \
  --project="${DEV_PROJECT}"

step "2. Trust GitHub, for ${GITHUB_REPO} only"
if gcloud iam workload-identity-pools describe "${WIF_POOL}" \
  --project="${PROD_PROJECT}" --location=global >/dev/null 2>&1; then
  echo "    pool exists"
else
  gcloud iam workload-identity-pools create "${WIF_POOL}" \
    --project="${PROD_PROJECT}" --location=global --display-name="GitHub"
fi

if gcloud iam workload-identity-pools providers describe "${WIF_PROVIDER}" \
  --project="${PROD_PROJECT}" --location=global \
  --workload-identity-pool="${WIF_POOL}" >/dev/null 2>&1; then
  echo "    provider exists"
else
  # attribute-condition: notes from any other repository on GitHub are refused.
  gcloud iam workload-identity-pools providers create-oidc "${WIF_PROVIDER}" \
    --project="${PROD_PROJECT}" --location=global \
    --workload-identity-pool="${WIF_POOL}" \
    --display-name="GitHub Actions" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
    --attribute-condition="assertion.repository == '${GITHUB_REPO}'"
fi

step "3. Deploy account"
ensure_service_account "${DEV_PROJECT}" "${DEV_DEPLOY_ACCOUNT}" "GitHub deploys to dev"

step "4. What it can do"
deployer="serviceAccount:${DEV_DEPLOY_ACCOUNT}"
grant_on_project "${DEV_PROJECT}" "${deployer}" roles/run.admin
grant_on_project "${DEV_PROJECT}" "${deployer}" roles/firebasehosting.admin
# The Firebase tool also checks that it may use the project's services.
grant_on_project "${DEV_PROJECT}" "${deployer}" roles/serviceusage.serviceUsageConsumer
# On prod: add images, in this one repository. Nothing else.
grant_on_image_repo "${deployer}" roles/artifactregistry.writer

# Deploying something that runs as another account needs permission to use that account.
for account in "${DEV_API_ACCOUNT}" "${DEV_MIGRATE_ACCOUNT}"; do
  echo "    may deploy things that run as ${account}"
  retry gcloud iam service-accounts add-iam-policy-binding "${account}" \
    --project="${DEV_PROJECT}" --member="${deployer}" \
    --role=roles/iam.serviceAccountUser --quiet
done

step "5. Only from the main branch"
retry gcloud iam service-accounts add-iam-policy-binding "${DEV_DEPLOY_ACCOUNT}" \
  --project="${DEV_PROJECT}" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROD_PROJECT_NUMBER}/locations/global/workloadIdentityPools/${WIF_POOL}/attribute.ref/refs/heads/main" \
  --quiet
echo "    set"

echo
echo "Done. Next: Firebase, then the first deploy (docs/deployment.md, \"Setting up dev\")."
