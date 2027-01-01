#!/usr/bin/env bash
#
# infra/40-cloud-run.sh — the backend and the migration job, on dev.
#
# WHAT IT DOES
#   1. Turns on the Google Cloud services it needs in the dev project.
#   2. Creates the two accounts the backend and the migration job run as.
#   3. Gives each only what it needs: its own secrets, and the way to the database.
#   4. Creates the backend (a Cloud Run service).
#   5. Creates the migration job (a Cloud Run job).
#   6. Keeps EXPA's sign-in codes out of the logs.
#
# THE FIRST RUN USES A STAND-IN
#   No image of our app exists until GitHub builds one, so both start with Google's "hello"
#   image. The first run of .github/workflows/deploy-dev.yml replaces it. Until then the
#   health check doesn't answer, and running the migration job fails.
#
# SAFE TO RE-RUN
#   Yes. It applies the settings below again and keeps whatever image is live.
#   This is also how to change a setting: edit it here, then run this.
#
# WHO CAN RUN IT
#   The Tech Lead, signed in as hello@aiesecaustralia.org, after 10-, 20- and 30-.
#       bash infra/40-cloud-run.sh
#
# CHECKING IT WORKED
#   It ends with the backend's own address. Opening it shows Google's "It's running!" page.

set -euo pipefail

# shellcheck source=infra/env.sh
source "$(dirname "$0")/env.sh"
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"

check_account

STAND_IN_IMAGE="us-docker.pkg.dev/cloudrun/container/hello"

# --- 1. Services ---------------------------------------------------------------------------
step "1. Turn on services"
gcloud services enable run.googleapis.com sqladmin.googleapis.com \
  secretmanager.googleapis.com iam.googleapis.com logging.googleapis.com \
  --project="${DEV_PROJECT}"

# --- 2. Accounts ---------------------------------------------------------------------------
step "2. Accounts"
ensure_service_account "${DEV_PROJECT}" "${DEV_API_ACCOUNT}" "Backend (dev)"
ensure_service_account "${DEV_PROJECT}" "${DEV_MIGRATE_ACCOUNT}" "Database migrations (dev)"

# --- 3. Permissions ------------------------------------------------------------------------
step "3. Permissions"
api="serviceAccount:${DEV_API_ACCOUNT}"
migrate="serviceAccount:${DEV_MIGRATE_ACCOUNT}"

# The app can't read the migrator's address, so it can't change its own tables.
grant_on_secret "${DEV_PROJECT}" database-url-app "${api}"
grant_on_secret "${DEV_PROJECT}" expa-client-id "${api}"
grant_on_secret "${DEV_PROJECT}" expa-client-secret "${api}"
grant_on_secret "${DEV_PROJECT}" database-url-migrator "${migrate}"

# The database server is in the prod project. This lets dev reach the server. Dev's
# database users still can't open prod's database (sql/roles.sql).
grant_on_project "${PROD_PROJECT}" "${api}" roles/cloudsql.client
grant_on_project "${PROD_PROJECT}" "${migrate}" roles/cloudsql.client

# Images are fetched by Cloud Run's own account in the dev project, not by the ones above.
# This makes sure that account exists.
retry gcloud beta services identity create --service=run.googleapis.com \
  --project="${DEV_PROJECT}"
grant_on_image_repo \
  "serviceAccount:service-${DEV_PROJECT_NUMBER}@serverless-robot-prod.iam.gserviceaccount.com" \
  roles/artifactregistry.reader

# --- 4. Backend ----------------------------------------------------------------------------
step "4. Backend '${API_SERVICE}'"

API_CURRENT_IMAGE="$(gcloud run services describe "${API_SERVICE}" \
  --project="${DEV_PROJECT}" --region="${REGION}" \
  --format='value(spec.template.spec.containers[0].image)' 2>/dev/null || true)"

# Both addresses are the public one, exactly (docs/deployment.md, "Two settings...").
API_SETTINGS="APP_BASE_URL=${DEV_URL}"
API_SETTINGS+=",FRONTEND_ORIGIN=${DEV_URL}"
API_SETTINGS+=",EXPA_AUTH_URL=https://auth.aiesec.org"
API_SETTINGS+=",EXPA_GRAPHQL_URL=https://gis-api.aiesec.org/graphql"
API_SETTINGS+=",ALLOWED_EMAIL_DOMAINS=aiesec.net"

API_SECRETS="DATABASE_URL=database-url-app:latest"
API_SECRETS+=",EXPA_CLIENT_ID=expa-client-id:latest"
API_SECRETS+=",EXPA_CLIENT_SECRET=expa-client-secret:latest"

# min 0: costs nothing while unused. The first visit after a break takes a few seconds.
# max 1: caps the cost, and the number of database connections.
# ingress all: Firebase Hosting can only forward to a backend that is open to the internet.
# no-invoker-iam-check: browsers can't sign in to Google Cloud, so Google must let every
#   request through. Our app does the checking. We don't use --allow-unauthenticated
#   because new organizations block it ("allUsers"), and that rule is worth keeping.
gcloud run deploy "${API_SERVICE}" \
  --project="${DEV_PROJECT}" \
  --region="${REGION}" \
  --image="${API_CURRENT_IMAGE:-${STAND_IN_IMAGE}}" \
  --service-account="${DEV_API_ACCOUNT}" \
  --min-instances=0 \
  --max-instances=1 \
  --cpu=1 \
  --memory=512Mi \
  --concurrency=40 \
  --cpu-throttling \
  --ingress=all \
  --no-invoker-iam-check \
  --set-cloudsql-instances="${SQL_CONNECTION}" \
  --set-env-vars="${API_SETTINGS}" \
  --set-secrets="${API_SECRETS}" \
  --quiet

# --- 5. Migration job ----------------------------------------------------------------------
step "5. Migration job '${DEV_MIGRATE_JOB}'"

JOB_CURRENT_IMAGE="$(gcloud run jobs describe "${DEV_MIGRATE_JOB}" \
  --project="${DEV_PROJECT}" --region="${REGION}" \
  --format='value(spec.template.spec.template.spec.containers[0].image)' 2>/dev/null || true)"

# max-retries 0: if a migration fails, a person should read why before it runs again.
gcloud run jobs deploy "${DEV_MIGRATE_JOB}" \
  --project="${DEV_PROJECT}" \
  --region="${REGION}" \
  --image="${JOB_CURRENT_IMAGE:-${STAND_IN_IMAGE}}" \
  --service-account="${DEV_MIGRATE_ACCOUNT}" \
  --command=/opt/venv/bin/alembic \
  --args=upgrade,head \
  --max-retries=0 \
  --task-timeout=10m \
  --set-cloudsql-instances="${SQL_CONNECTION}" \
  --set-secrets="DATABASE_URL=database-url-migrator:latest" \
  --quiet

# --- 6. Logs -------------------------------------------------------------------------------
# Cloud Run logs the full address of every request. The one EXPA sends people back to
# contains a one-time sign-in code, and we never log those (design §5.5).
step "6. Keep sign-in codes out of the logs"
EXCLUSION="expa-callback"
CURRENT_EXCLUSIONS="$(gcloud logging sinks describe _Default --project="${DEV_PROJECT}" \
  --format='value(exclusions[].name)')"
if [[ "${CURRENT_EXCLUSIONS}" == *"${EXCLUSION}"* ]]; then
  echo "    already set"
else
  gcloud logging sinks update _Default --project="${DEV_PROJECT}" --quiet \
    --add-exclusion="name=${EXCLUSION},filter=resource.type=\"cloud_run_revision\" AND httpRequest.requestUrl:\"/api/v1/auth/callback\""
fi

echo
echo "Done. The backend's own address:"
gcloud run services describe "${API_SERVICE}" --project="${DEV_PROJECT}" \
  --region="${REGION}" --format='value(status.url)'
echo "Next: bash infra/50-wif-github.sh   (45 comes later, after the first deploy)"
