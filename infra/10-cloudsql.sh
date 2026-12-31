#!/usr/bin/env bash
#
# infra/10-cloudsql.sh — the database server, its two databases and their users.
#
# COSTS MONEY
#   This is the one part with a real monthly bill: roughly AU$17-22, from the moment the
#   server exists, used or not (docs/costs.md). It asks before creating it.
#
# WHAT IT DOES
#   1. Turns on the Google Cloud services it needs, in both projects.
#   2. Creates the Postgres 16 server in Sydney, in the prod project (it holds prod's data,
#      so it gets prod's tighter access). This can take several minutes.
#   3. Makes a password for the server's admin user, `postgres`.
#   4. Makes a password for each database user, and saves the address the app connects with.
#   5. Creates the databases and users, and checks dev and prod are kept apart (sql/roles.sql).
#   6. Lets the developers group reach the server. The databases' own rules keep them out
#      of prod.
#
# SAFE TO RE-RUN
#   Yes. It keeps the server, passwords and data that exist. If it stopped halfway, run it
#   again. It doesn't update the settings of a server that already exists.
#
# WHO CAN RUN IT
#   The Tech Lead, signed in as hello@aiesecaustralia.org, after 00-org-and-projects.sh:
#       bash infra/10-cloudsql.sh
#   Easiest from Cloud Shell. A laptop also needs: brew install cloud-sql-proxy libpq
#
# CHECKING IT WORKED
#   It ends with "roles OK" and "Done". To see the server:
#       gcloud sql instances describe membership-tool-db --project=aiesec-au-mt-prod
#
# WHAT IT DOESN'T DO
#   - Create tables: the migration job does, on the first deploy.
#   - Print any password. They are only in Secret Manager.

set -euo pipefail

# shellcheck source=infra/env.sh
source "$(dirname "$0")/env.sh"
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"

check_account
need psql "brew install libpq   (then follow what brew says about PATH)"
need cloud-sql-proxy "brew install cloud-sql-proxy   (Cloud Shell: docs/deployment.md, step 2)"
need openssl "brew install openssl"

# The admin login is saved in the prod project, where only admins can read it.
ADMIN_SECRET="db-admin-password"
PROXY_PORT=6543

# --- 1. Services ---------------------------------------------------------------------------
# dev needs the Cloud SQL one too, because dev's app connects to the server in prod.
step "1. Turn on services"
for project in "${PROD_PROJECT}" "${DEV_PROJECT}"; do
  echo "    ${project}"
  gcloud services enable sqladmin.googleapis.com secretmanager.googleapis.com \
    --project="${project}"
done

# --- 2. Server -----------------------------------------------------------------------------
step "2. Database server '${SQL_INSTANCE}'"

if gcloud sql instances describe "${SQL_INSTANCE}" --project="${PROD_PROJECT}" >/dev/null 2>&1; then
  echo "    exists, leaving its settings alone"
else
  confirm "This creates the database server. Billing starts now (roughly AU\$17-22 a month)."
  # edition: must be written out. Postgres 16 otherwise gets Enterprise Plus, which doesn't
  #   offer this small size and costs far more.
  # tier: the smallest there is. No uptime promise from Google, accepted for now.
  # backups: daily, 7 kept, plus 7 days of logs, so we can go back to any minute in the
  #   last week. Also the privacy limit: deleted data is gone from backups after 7 days.
  # times are in UTC: 16:00 is 2am in Sydney, and Saturday 17:00 is Sunday 3am (an hour
  #   later in summer).
  # assign-ip with no authorised networks: nobody can connect directly, only through
  #   Google's own signed-in connections.
  gcloud sql instances create "${SQL_INSTANCE}" \
    --project="${PROD_PROJECT}" \
    --database-version=POSTGRES_16 \
    --edition=enterprise \
    --tier=db-f1-micro \
    --region="${REGION}" \
    --availability-type=zonal \
    --storage-type=SSD \
    --storage-size=10 \
    --storage-auto-increase \
    --backup-start-time=16:00 \
    --retained-backups-count=7 \
    --enable-point-in-time-recovery \
    --retained-transaction-log-days=7 \
    --maintenance-window-day=SAT \
    --maintenance-window-hour=17 \
    --assign-ip \
    --ssl-mode=ENCRYPTED_ONLY \
    --deletion-protection
fi

# --- 3. Admin password ---------------------------------------------------------------------
step "3. Admin password"

if ! secret_exists "${PROD_PROJECT}" "${ADMIN_SECRET}"; then
  random_password | save_secret "${PROD_PROJECT}" "${ADMIN_SECRET}"
fi
PGPASSWORD="$(read_secret "${PROD_PROJECT}" "${ADMIN_SECRET}")"
export PGPASSWORD

# Given to gcloud in a private temporary file, because arguments are visible to other
# programs. Set on every run, so the server always matches Secret Manager.
WORK_DIR="$(mktemp -d)"
PROXY_PID=""
clean_up() {
  [[ -z "${PROXY_PID}" ]] || kill "${PROXY_PID}" 2>/dev/null || true
  rm -rf "${WORK_DIR}"
}
trap clean_up EXIT

(umask 077 && printf -- '--password: "%s"\n' "${PGPASSWORD}" >"${WORK_DIR}/flags.yaml")
gcloud sql users set-password postgres \
  --instance="${SQL_INSTANCE}" --project="${PROD_PROJECT}" \
  --flags-file="${WORK_DIR}/flags.yaml" --quiet
echo "    set"

# --- 4. Database users' passwords ----------------------------------------------------------
# Each secret holds the whole address the app connects with (DATABASE_URL). Dev's are in the
# dev project and prod's in the prod project, under the same names.
step "4. Connection addresses"

# Puts the password for one user in PASSWORD: the saved one, or a new one.
ensure_database_url() { # project, secret, user, database
  if secret_exists "$1" "$2"; then
    PASSWORD="$(read_secret "$1" "$2" | sed -E 's#^[^:]+://[^:]+:([^@]+)@.*$#\1#')"
    echo "    $1/$2 exists"
  else
    PASSWORD="$(random_password)"
    printf 'postgresql+psycopg://%s:%s@/%s?host=/cloudsql/%s' \
      "$3" "${PASSWORD}" "$4" "${SQL_CONNECTION}" | save_secret "$1" "$2"
  fi
}

ensure_database_url "${DEV_PROJECT}" database-url-migrator membership_tool_migrator_dev membership_dev
export MIGRATOR_DEV_PASSWORD="${PASSWORD}"
ensure_database_url "${DEV_PROJECT}" database-url-app membership_tool_app_dev membership_dev
export APP_DEV_PASSWORD="${PASSWORD}"
ensure_database_url "${PROD_PROJECT}" database-url-migrator membership_tool_migrator_prod membership_prod
export MIGRATOR_PROD_PASSWORD="${PASSWORD}"
ensure_database_url "${PROD_PROJECT}" database-url-app membership_tool_app_prod membership_prod
export APP_PROD_PASSWORD="${PASSWORD}"

# --- 5. Databases and users ----------------------------------------------------------------
# The proxy is Google's tool for reaching the server: it signs in as you and encrypts the
# connection. It only listens on this computer, and stops when the script does.
step "5. Databases and users"

cloud-sql-proxy --gcloud-auth --address=127.0.0.1 --port="${PROXY_PORT}" "${SQL_CONNECTION}" \
  >"${WORK_DIR}/proxy.log" 2>&1 &
PROXY_PID=$!

ADMIN_DB="host=127.0.0.1 port=${PROXY_PORT} user=postgres dbname=postgres sslmode=disable"
for attempt in $(seq 1 15); do
  psql "${ADMIN_DB}" -qtAc 'SELECT 1' >/dev/null 2>&1 && break
  if [[ "${attempt}" == 15 ]]; then
    cat "${WORK_DIR}/proxy.log"
    fail "couldn't connect to the database server. The lines above say why."
  fi
  sleep 2
done

psql "${ADMIN_DB}" --no-psqlrc --quiet --file="$(dirname "$0")/sql/roles.sql"

# --- 6. Developers -------------------------------------------------------------------------
step "6. Developers group"
grant_on_project "${PROD_PROJECT}" "group:${DEVELOPERS_GROUP}" roles/cloudsql.client

echo
echo "Done. Next: bash infra/20-artifact-registry.sh"
