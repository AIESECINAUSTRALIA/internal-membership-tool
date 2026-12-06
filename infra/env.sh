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
