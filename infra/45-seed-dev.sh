#!/usr/bin/env bash
#
# infra/45-seed-dev.sh — fills dev with made-up data, and lets you sign in to it.
#
# RUN IT ONCE, AFTER THE FIRST DEPLOY
#   The number is out of order on purpose: it needs the tables that the first deploy makes.
#
# WHY IT'S NEEDED
#   Someone can only sign in if they're already in the database, and people are added by
#   someone who is signed in. This adds the first person: you, as an MC Director.
#
# WHAT IT DOES
#   1. Asks for your name and AIESEC email.
#   2. Runs the same seeds as `make seed seed-demo` on dev, as a Cloud Run job. It runs in
#      Google Cloud because the seed makes thousands of small requests, which would be very
#      slow from far away.
#   3. Deletes the job, and the temporary secret that held your name and email.
#
# ONLY YOUR OWN DETAILS
#   Dev never holds other real people's details (docs/auth.md, "EXPA backend setup").
#   Everyone else it creates is made up.
#
# SAFE TO RE-RUN
#   Yes, it does no harm: once the demo data is there, the seed refuses to run again. If it
#   failed the first time, nothing from the demo was saved, so fix the cause and run it again.
#
# WHO CAN RUN IT
#   The Tech Lead, signed in as hello@aiesecaustralia.org:
#       bash infra/45-seed-dev.sh
#
# CHECKING IT WORKED
#   Sign in at https://members-dev.aiesecaustralia.org (once the domain is connected).

set -euo pipefail

# shellcheck source=infra/env.sh
source "$(dirname "$0")/env.sh"
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"

check_account
need python3 "brew install python"

TESTER_SECRET="first-tester"

step "1. Check the app is deployed"
IMAGE="$(gcloud run services describe "${API_SERVICE}" \
  --project="${DEV_PROJECT}" --region="${REGION}" \
  --format='value(spec.template.spec.containers[0].image)')"
[[ "${IMAGE}" == "${API_IMAGE}"* ]] ||
  fail "dev is still on the stand-in image. Run the deploy-dev workflow on GitHub first."
echo "    yes"

step "2. Who are you?"
echo "    Use the AIESEC email on your EXPA profile, not the address you log in with."
read -r -p "    Your full name: " TESTER_NAME
read -r -p "    Your AIESEC email: " TESTER_EMAIL
[[ -n "${TESTER_NAME}" ]] || fail "the name is empty."
[[ "${TESTER_EMAIL}" =~ ^[^@[:space:]]+@aiesec\.net$ ]] ||
  fail "the email must end in @aiesec.net, the only domain dev accepts."
confirm "Add this person to dev as an MC Director, with the made-up demo data."

step "3. Run the seeds"
# Whatever happens next, don't leave the name and email behind.
trap 'gcloud secrets delete "${TESTER_SECRET}" --project="${DEV_PROJECT}" --quiet >/dev/null 2>&1 || true' EXIT

# Python writes the file, so a comma or quote in a name can't break it.
TESTER_NAME="${TESTER_NAME}" TESTER_EMAIL="${TESTER_EMAIL}" python3 - <<'PYTHON' |
import csv, os, sys

rows = csv.writer(sys.stdout, lineterminator="\n")
rows.writerow(["email", "full_name", "lc_short_code", "position_key", "function_key"])
rows.writerow([os.environ["TESTER_EMAIL"], os.environ["TESTER_NAME"], "MC", "mcd", ""])
PYTHON
  save_secret "${DEV_PROJECT}" "${TESTER_SECRET}"
grant_on_secret "${DEV_PROJECT}" "${TESTER_SECRET}" "serviceAccount:${DEV_API_ACCOUNT}"

SEEDS="set -e"
for seed in seed_lookups seed_attributes seed_metrics seed_demo; do
  SEEDS+="; /opt/venv/bin/python -m app.seeds.${seed}"
done

# ^|^ tells gcloud to split the arguments on | instead of commas.
gcloud run jobs deploy "${DEV_SEED_JOB}" \
  --project="${DEV_PROJECT}" \
  --region="${REGION}" \
  --image="${IMAGE}" \
  --service-account="${DEV_API_ACCOUNT}" \
  --command=/bin/sh \
  --args="^|^-c|${SEEDS}" \
  --memory=1Gi \
  --max-retries=0 \
  --task-timeout=30m \
  --set-cloudsql-instances="${SQL_CONNECTION}" \
  --set-env-vars=PRESENTERS_FILE=/secrets/presenters.csv \
  --set-secrets="DATABASE_URL=database-url-app:latest,/secrets/presenters.csv=${TESTER_SECRET}:latest" \
  --quiet

if ! gcloud run jobs execute "${DEV_SEED_JOB}" \
  --project="${DEV_PROJECT}" --region="${REGION}" --wait; then
  fail "the seed failed. The link above opens its log. 'Demo data is already here' means it had already run."
fi

gcloud run jobs delete "${DEV_SEED_JOB}" --project="${DEV_PROJECT}" --region="${REGION}" --quiet

echo
echo "Done. Next: connect the domain (docs/deployment.md, \"Setting up dev\")."
