# infra/env.sh — the names every infra script shares.
#
# Every script in infra/ starts with `source "$(dirname "$0")/env.sh"`, so a name is
# written down once, here. If something is renamed in the console, change it here in the
# same PR (see docs/access-and-ownership.md, "Changing this setup").
#
# Nothing in this file is a secret. These are IDs and names that anyone with access to the
# projects can already see. Passwords, keys and client secrets live in Secret Manager and
# Bitwarden, never in this repo.
#
# As built: 2026-12-01 (DEV-78).

# --- Organization --------------------------------------------------------------------------
# The Google Cloud organization belongs to the aiesecaustralia.org Google Workspace.
# Find the ID with: gcloud organizations list
export ORG_ID="954556687489"
export ORG_DOMAIN="aiesecaustralia.org"

# --- Folder and projects -------------------------------------------------------------------
# One folder holds both membership tool projects. 00-org-and-projects.sh looks the folder up
# by this display name (its ID is 656670786427, recorded in docs/access-and-ownership.md).
export FOLDER_NAME="internal-membership-tool"

# Project IDs are global across all of Google Cloud and can never be reused or renamed.
# Display names can change, and may only use letters, numbers, spaces, hyphens, quotes and !
# (no brackets).
export PROD_PROJECT="aiesec-au-mt-prod"
export PROD_PROJECT_NAME="Membership Tool - Prod"
export DEV_PROJECT="aiesec-au-mt-dev"
export DEV_PROJECT_NAME="Membership Tool - Dev"

# Every resource we create (Cloud SQL, Cloud Run, Artifact Registry, secrets) lives in
# Sydney.
export REGION="australia-southeast1"

# --- Billing -------------------------------------------------------------------------------
# The billing account shared by all of AIESEC Australia's software dev teams (AUD).
# Display name "AIESECAustralia". Trust the ID, not the name: names can be changed.
# Find it with: gcloud billing accounts list   (use the row with OPEN: True)
export BILLING_ACCOUNT_ID="015407-260BFC-0EBF39"

# --- Groups --------------------------------------------------------------------------------
# Google Workspace groups on aiesecaustralia.org. Every Google Cloud role goes to one of
# these, never to a named person. Only aiesecaustralia.org accounts can be members, so
# people's own @aiesec.net accounts can't (docs/access-and-ownership.md §3).

# Admins: Organization Admin, Owner and Billing Account Administrator. Also receives every
# budget and monitoring alert. Its member is hello@aiesecaustralia.org, the operator account
# that only the Tech Lead uses.
export ADMINS_GROUP="gcp-org-admins@${ORG_DOMAIN}"

# Developers: edit on dev, read-only on prod, no prod secrets and no prod database.
# Empty today (devs only have @aiesec.net accounts). Kept so the roles are ready once devs
# have aiesecaustralia.org accounts.
export DEVELOPERS_GROUP="membership-tool-developers@${ORG_DOMAIN}"

# Where alerts are sent. Today this is the admins group. It's a separate name so a future
# team can send alerts to their own group by changing this one line.
export ALERTS_GROUP="${ADMINS_GROUP}"

# --- Project numbers -----------------------------------------------------------------------
# Google also gives every project a number, and some account names are built from it. Fixed
# for the life of the project. Find it with: gcloud projects describe <project id>
export PROD_PROJECT_NUMBER="825729208626"
export DEV_PROJECT_NUMBER="616641897532"

# --- What runs the app ---------------------------------------------------------------------
# Spelled out so someone new can tell what each thing is (Tech Lead, 2026-12-31). Service
# account names can't be longer than 30 characters, nor can Firebase site names.

# The database server (Cloud SQL). One for both environments, in the prod project. The
# databases on it are membership_dev and membership_prod; its users are in sql/roles.sql.
export SQL_INSTANCE="membership-tool-db"
export SQL_CONNECTION="${PROD_PROJECT}:${REGION}:${SQL_INSTANCE}"

# Where the backend's Docker images are kept, in the prod project (Artifact Registry).
export IMAGE_REPO="membership-tool"
export API_IMAGE="${REGION}-docker.pkg.dev/${PROD_PROJECT}/${IMAGE_REPO}/api"

# The backend (Cloud Run service). The same name in both projects, because
# frontend/firebase.json forwards /api to it by name.
export API_SERVICE="membership-tool-api"

# dev: jobs that run once and stop (Cloud Run jobs), and the web address.
export DEV_MIGRATE_JOB="membership-tool-migrate-dev"
export DEV_SEED_JOB="membership-tool-seed-dev"
export DEV_URL="https://members-dev.aiesecaustralia.org"

# dev: the accounts the running parts use (service accounts, not people).
export DEV_API_ACCOUNT="membership-tool-api-dev@${DEV_PROJECT}.iam.gserviceaccount.com"
export DEV_MIGRATE_ACCOUNT="membership-tool-migrate-dev@${DEV_PROJECT}.iam.gserviceaccount.com"
export DEV_DEPLOY_ACCOUNT="github-deploy-dev@${DEV_PROJECT}.iam.gserviceaccount.com"

# --- GitHub --------------------------------------------------------------------------------
# The only repository allowed to deploy. Capital letters matter here.
export GITHUB_REPO="AIESECINAUSTRALIA/internal-membership-tool"
export WIF_POOL="github"
export WIF_PROVIDER="github-actions"
