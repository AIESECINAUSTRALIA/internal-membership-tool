#!/usr/bin/env bash
#
# infra/70-budget.sh — budget alerts on the dev teams' billing account.
#
# WHAT IT DOES
#   Sets up two budgets on the whole billing account in infra/env.sh. The account is
#   shared by all of AIESEC Australia's software dev teams, so every project on it counts
#   (the membership tool's prod and dev, and anything added later, such as the website).
#
#   1. "Dev teams - yearly ceiling"   AU$500 per calendar year. This is the hard limit the
#      dev teams have agreed to stay under (CLAUDE.md, Tech & infra defaults).
#   2. "Dev teams - monthly early warning"   AU$35 per month. The yearly budget alone would
#      only alert once a lot was already spent; the monthly one catches a spike within
#      weeks. 12 × AU$35 = AU$420, which leaves room under the AU$500 ceiling.
#
#   Each budget emails ALERTS_GROUP at 50%, 90% and 100% of actual spend, and when the
#   forecast says spend will reach 100% by the end of the period. What to do when one
#   arrives: docs/costs.md (DEV-80) or, until it exists, design doc §11.
#
# THERE IS NO AUTOMATIC SPENDING CAP, ON PURPOSE
#   Google Cloud budgets only send alerts. A cap would need a script that turns off billing,
#   and turning off billing shuts down, and can delete, the prod database and app. That is
#   worse than a surprise bill. Don't add one. A person reads the alert and acts.
#
# SAFE TO RE-RUN
#   Finds the email channel and each budget by name. Creates them if missing, otherwise
#   updates them to match this script.
#
# WHO CAN RUN IT
#   The Tech Lead, signed in as hello@aiesecaustralia.org (Billing Account Administrator
#   through gcp-org-admins@), after 00-org-and-projects.sh has turned on the APIs:
#       bash infra/70-budget.sh
#
# CHECKING IT WORKS
#   The first alert can take a day to arrive. To test the email path without waiting, set a
#   budget to a tiny amount (e.g. 1AUD) in the console, wait for the 50% email to reach
#   ALERTS_GROUP, then re-run this script to put it back.

set -euo pipefail

# shellcheck source=infra/env.sh
source "$(dirname "$0")/env.sh"

if ! command -v gcloud >/dev/null 2>&1; then
  echo "gcloud isn't installed. Run this from Cloud Shell, or install the Google Cloud CLI"
  echo "(macOS: brew install --cask google-cloud-sdk) and sign in with: gcloud auth login"
  exit 1
fi

step() {
  echo
  echo "==> $*"
}

# Budget API requests are billed to (and need their API turned on in) a project. We use
# prod. This is the project that pays for the API call, not a filter on what the budget
# watches.
QUOTA_PROJECT="${PROD_PROJECT}"

# --- 1. Email channel for alerts -----------------------------------------------------------
# Budgets can always email the billing account's admins, but that may not reach people who
# get the role through a group. So we also send to ALERTS_GROUP through a Monitoring email
# channel. The group must allow posting from "Anyone on the web", or Google's emails are
# dropped (docs/access-and-ownership.md).
step "1. Email channel → ${ALERTS_GROUP}"

CHANNEL_NAME="Budget alerts (${ALERTS_GROUP})"

find_channel() {
  gcloud beta monitoring channels list \
    --project="${QUOTA_PROJECT}" \
    --filter="type=\"email\" AND labels.email_address=\"${ALERTS_GROUP}\"" \
    --format="value(name)" \
    --limit=1
}

CHANNEL="$(find_channel)"
if [[ -z "${CHANNEL}" ]]; then
  echo "    not found, creating it"
  gcloud beta monitoring channels create \
    --project="${QUOTA_PROJECT}" \
    --display-name="${CHANNEL_NAME}" \
    --type=email \
    --channel-labels="email_address=${ALERTS_GROUP}"
  CHANNEL="$(find_channel)"
else
  echo "    exists (${CHANNEL})"
fi

# --- 2. Alert thresholds -------------------------------------------------------------------
# The same four alerts for both budgets: 50%, 90% and 100% of actual spend, and 100% of
# forecast spend. gcloud takes them in two different forms, so they're written twice.
# Keep the two lists the same.
#
# For `budgets create`: one --threshold-rule flag per alert.
THRESHOLD_FLAGS=(
  --threshold-rule=percent=0.5
  --threshold-rule=percent=0.9
  --threshold-rule=percent=1.0
  --threshold-rule=percent=1.0,basis=forecasted-spend
)

# For `budgets update`: a file that replaces all the budget's alerts (update doesn't accept
# --threshold-rule).
THRESHOLDS_FILE="$(mktemp)"
trap 'rm -f "${THRESHOLDS_FILE}"' EXIT
cat >"${THRESHOLDS_FILE}" <<'EOF'
[
  {"thresholdPercent": 0.5},
  {"thresholdPercent": 0.9},
  {"thresholdPercent": 1.0},
  {"thresholdPercent": 1.0, "spendBasis": "FORECASTED_SPEND"}
]
EOF

# --- 3. Budgets ----------------------------------------------------------------------------
# ensure_budget <display name> <amount, e.g. 500AUD> <calendar period: month | year>
ensure_budget() {
  local display_name="$1"
  local amount="$2"
  local period="$3"
  local existing

  existing="$(gcloud billing budgets list \
    --billing-account="${BILLING_ACCOUNT_ID}" \
    --billing-project="${QUOTA_PROJECT}" \
    --filter="displayName=\"${display_name}\"" \
    --format="value(name)" \
    --limit=1)"

  if [[ -z "${existing}" ]]; then
    echo "    '${display_name}' not found, creating it (${amount} per ${period})"
    gcloud billing budgets create \
      --billing-account="${BILLING_ACCOUNT_ID}" \
      --billing-project="${QUOTA_PROJECT}" \
      --display-name="${display_name}" \
      --budget-amount="${amount}" \
      --calendar-period="${period}" \
      "${THRESHOLD_FLAGS[@]}" \
      --notifications-rule-monitoring-notification-channels="${CHANNEL}" \
      >/dev/null
  else
    echo "    '${display_name}' exists, updating it (${amount} per ${period})"
    # `beta` on purpose: the non-beta `gcloud billing budgets update` crashes with
    # "AttributeError: ... no attribute 'updateMask'" (Cloud SDK 594.0.1, 2026-12-05).
    # Try dropping `beta` again after a gcloud upgrade. Beta names the channel flag
    # differently (--all-updates-rule-… instead of --notifications-rule-…); same setting.
    gcloud beta billing budgets update "${existing}" \
      --billing-account="${BILLING_ACCOUNT_ID}" \
      --billing-project="${QUOTA_PROJECT}" \
      --budget-amount="${amount}" \
      --calendar-period="${period}" \
      --threshold-rules-from-file="${THRESHOLDS_FILE}" \
      --all-updates-rule-monitoring-notification-channels="${CHANNEL}" \
      >/dev/null
  fi
}

step "3. Budgets on billing account ${BILLING_ACCOUNT_ID}"
ensure_budget "Dev teams - yearly ceiling" "500AUD" "year"
ensure_budget "Dev teams - monthly early warning" "35AUD" "month"

# --- Done ----------------------------------------------------------------------------------
step "Done"
cat <<EOF
    Check both budgets:

      gcloud billing budgets list --billing-account=${BILLING_ACCOUNT_ID} \\
        --billing-project=${QUOTA_PROJECT} \\
        --format="table(displayName, amount.specifiedAmount.units, budgetFilter.calendarPeriod)"
EOF
