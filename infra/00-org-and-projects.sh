#!/usr/bin/env bash
#
# infra/00-org-and-projects.sh — the Google Cloud foundation for the membership tool.
#
# WHAT IT DOES
#   1. Finds (or creates) the folder that holds the membership tool projects.
#   2. Finds (or creates) the prod and dev projects inside that folder.
#   3. Links both projects to the billing account.
#   4. Turns on the Google Cloud APIs the later scripts need.
#   5. Gives the Workspace groups their roles. Only groups, never a named person.
#
# SAFE TO RE-RUN
#   Every step checks what already exists before changing anything. Running it twice in a
#   row should change nothing the second time. If the console and this script disagree, the
#   script is the record: copy the console change back into it in the same PR.
#
# WHO CAN RUN IT
#   The Tech Lead, signed in as hello@aiesecaustralia.org (a member of gcp-org-admins@; it
#   changes org-level permissions). See docs/access-and-ownership.md §3 for why.
#   Either from your laptop (gcloud auth login → pick hello@), or from Cloud Shell
#   (console.cloud.google.com → the >_ icon), which already has gcloud:
#       git clone <this repo> && cd internal-membership-tool
#       bash infra/00-org-and-projects.sh
#
# WHAT MUST ALREADY EXIST (console-only steps, see docs/access-and-ownership.md)
#   - The organization (created when a Workspace super admin first opened Google Cloud).
#   - The Workspace groups in infra/env.sh, created in admin.google.com.
#   - The billing account in infra/env.sh, created in the console (Billing → Create account).
#
# WHAT IT DOESN'T DO
#   - Budgets: infra/70-budget.sh.
#   - Cloud SQL, Artifact Registry and secrets: 10-, 20- and 30- (DEV-80). 10-cloudsql.sh
#     also gives the developers group Cloud SQL Client on the instance, so devs can reach
#     the dev database (the database's own CONNECT rules keep them out of prod).

set -euo pipefail

# shellcheck source=infra/env.sh
source "$(dirname "$0")/env.sh"

if ! command -v gcloud >/dev/null 2>&1; then
  echo "gcloud isn't installed. Run this from Cloud Shell, or install the Google Cloud CLI"
  echo "(macOS: brew install --cask google-cloud-sdk) and sign in with: gcloud auth login"
  exit 1
fi

# Prints a step heading so the output is easy to follow.
step() {
  echo
  echo "==> $*"
}

# --- Helpers: grant a role to a GROUP ------------------------------------------------------
# These helpers only take a group email and add the "group:" prefix themselves, so this
# script can't grant anything to an individual. That's a rule of this project: people get
# access by being in a group, so removing them from the group removes all their access.
#
# add-iam-policy-binding does nothing if the group already has the role, so these are safe
# to re-run. Output is hidden because gcloud prints the whole policy every time.

grant_org_role() {
  local group="$1"
  local role="$2"
  echo "    org      ${role} → ${group}"
  gcloud organizations add-iam-policy-binding "${ORG_ID}" \
    --member="group:${group}" \
    --role="${role}" \
    --condition=None \
    --quiet >/dev/null
}

grant_project_role() {
  local project="$1"
  local group="$2"
  local role="$3"
  echo "    ${project}  ${role} → ${group}"
  gcloud projects add-iam-policy-binding "${project}" \
    --member="group:${group}" \
    --role="${role}" \
    --condition=None \
    --quiet >/dev/null
}

# --- 1. Folder -----------------------------------------------------------------------------
step "1. Folder '${FOLDER_NAME}'"

find_folder_id() {
  gcloud resource-manager folders list \
    --organization="${ORG_ID}" \
    --filter="displayName=\"${FOLDER_NAME}\"" \
    --format="value(name.basename())"
}

FOLDER_ID="$(find_folder_id)"
if [[ -z "${FOLDER_ID}" ]]; then
  echo "    not found, creating it"
  gcloud resource-manager folders create \
    --display-name="${FOLDER_NAME}" \
    --organization="${ORG_ID}"
  FOLDER_ID="$(find_folder_id)"
else
  echo "    exists (folders/${FOLDER_ID})"
fi

# --- 2. Projects ---------------------------------------------------------------------------
step "2. Projects"

ensure_project() {
  local project="$1"
  local display_name="$2"
  if gcloud projects describe "${project}" >/dev/null 2>&1; then
    echo "    ${project} exists"
  else
    echo "    ${project} not found, creating it"
    gcloud projects create "${project}" \
      --folder="${FOLDER_ID}" \
      --name="${display_name}"
  fi
}

ensure_project "${PROD_PROJECT}" "${PROD_PROJECT_NAME}"
ensure_project "${DEV_PROJECT}" "${DEV_PROJECT_NAME}"

# --- 3. Billing ----------------------------------------------------------------------------
# Without billing, a project can't run anything that costs money (Cloud SQL, Cloud Run...).
# Both projects use the dev teams' shared billing account. The budgets in 70-budget.sh
# watch the whole account.
step "3. Link billing account ${BILLING_ACCOUNT_ID}"

ensure_billing() {
  local project="$1"
  local current
  current="$(gcloud billing projects describe "${project}" \
    --format="value(billingAccountName)")"
  if [[ "${current}" == "billingAccounts/${BILLING_ACCOUNT_ID}" ]]; then
    echo "    ${project} already linked"
  else
    echo "    ${project} linking (was: '${current:-none}')"
    gcloud billing projects link "${project}" \
      --billing-account="${BILLING_ACCOUNT_ID}"
  fi
}

ensure_billing "${PROD_PROJECT}"
ensure_billing "${DEV_PROJECT}"

# --- 4. APIs -------------------------------------------------------------------------------
# A project can only use a Google Cloud service once its API is turned on. Turning on an API
# that's already on does nothing. Later scripts turn on what they need (Cloud SQL, Cloud
# Run...); these are the ones the foundation itself uses.
#   cloudresourcemanager, iam  - folders, projects and permissions
#   cloudbilling               - billing links
#   monitoring                 - email channels that budget alerts are sent through
#   billingbudgets (prod only) - budgets; prod is the project 70-budget.sh bills its
#                                requests to
step "4. Turn on APIs"

echo "    ${PROD_PROJECT}"
gcloud services enable \
  cloudresourcemanager.googleapis.com \
  iam.googleapis.com \
  cloudbilling.googleapis.com \
  monitoring.googleapis.com \
  billingbudgets.googleapis.com \
  --project="${PROD_PROJECT}"

echo "    ${DEV_PROJECT}"
gcloud services enable \
  cloudresourcemanager.googleapis.com \
  iam.googleapis.com \
  cloudbilling.googleapis.com \
  monitoring.googleapis.com \
  --project="${DEV_PROJECT}"

# --- 5. Permissions ------------------------------------------------------------------------
# Who can do what. The reasons are in docs/access-and-ownership.md.
step "5. Group roles"

# Admins: run the organization and its billing. One group does all of this on purpose: the
# team is small, and one group is easier to keep at ≥2 people than several.
grant_org_role "${ADMINS_GROUP}" "roles/resourcemanager.organizationAdmin"
grant_org_role "${ADMINS_GROUP}" "roles/resourcemanager.folderAdmin"
grant_org_role "${ADMINS_GROUP}" "roles/resourcemanager.folderCreator"
grant_org_role "${ADMINS_GROUP}" "roles/owner"
grant_org_role "${ADMINS_GROUP}" "roles/billing.admin"

# Admins also own each project directly. The org-level Owner above already covers this; the
# project-level grant is here so each project's own IAM page shows who is in charge.
grant_project_role "${PROD_PROJECT}" "${ADMINS_GROUP}" "roles/owner"
grant_project_role "${DEV_PROJECT}" "${ADMINS_GROUP}" "roles/owner"

# Developers on dev: build and change anything, and read dev secrets.
grant_project_role "${DEV_PROJECT}" "${DEVELOPERS_GROUP}" "roles/editor"
grant_project_role "${DEV_PROJECT}" "${DEVELOPERS_GROUP}" "roles/secretmanager.secretAccessor"

# Developers on prod: look but don't touch. They can read logs, errors and dashboards to help
# debug, but can't change anything, read prod secrets or connect to the prod database.
grant_project_role "${PROD_PROJECT}" "${DEVELOPERS_GROUP}" "roles/viewer"
grant_project_role "${PROD_PROJECT}" "${DEVELOPERS_GROUP}" "roles/logging.viewer"
grant_project_role "${PROD_PROJECT}" "${DEVELOPERS_GROUP}" "roles/errorreporting.viewer"
grant_project_role "${PROD_PROJECT}" "${DEVELOPERS_GROUP}" "roles/monitoring.viewer"

# --- Done ----------------------------------------------------------------------------------
step "Done"
cat <<EOF
    Check that every role is held by a group (no "user:" lines, except the ones still to be
    cleaned up, see docs/access-and-ownership.md):

      gcloud organizations get-iam-policy ${ORG_ID} \\
        --flatten="bindings[].members" --format="table(bindings.members, bindings.role)"
      gcloud projects get-iam-policy ${PROD_PROJECT} \\
        --flatten="bindings[].members" --format="table(bindings.members, bindings.role)"
      gcloud projects get-iam-policy ${DEV_PROJECT} \\
        --flatten="bindings[].members" --format="table(bindings.members, bindings.role)"
EOF
