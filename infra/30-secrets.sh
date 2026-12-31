#!/usr/bin/env bash
#
# infra/30-secrets.sh — the EXPA sign-in details for dev.
#
# WHAT IT DOES
#   Asks for the EXPA app's Application UID and Secret, and saves them in Secret Manager in
#   the dev project. What you paste isn't shown, printed or kept in your shell history.
#   Also checks that 10-cloudsql.sh saved the database addresses.
#
# BEFORE YOU START
#   Have the EXPA production app open (auth.aiesec.org/developers/oauth_applications), or
#   its Bitwarden item.
#
# SAFE TO RE-RUN
#   Yes. It skips a secret that exists. To replace them, for example after a new secret was
#   made on EXPA:   bash infra/30-secrets.sh --replace
#   The running app picks up a new value at its next deploy.
#
# WHO CAN RUN IT
#   The Tech Lead, signed in as hello@aiesecaustralia.org, after 10-cloudsql.sh.
#
# WHAT IT DOESN'T DO
#   - No EXPA access token. That's for reading exchange numbers, not signing in, and dev
#     shows made-up numbers. It comes with the scheduled sync.
#   - Nothing for prod (DEV-84).

set -euo pipefail

# shellcheck source=infra/env.sh
source "$(dirname "$0")/env.sh"
# shellcheck source=infra/lib.sh
source "$(dirname "$0")/lib.sh"

check_account

REPLACE="${1:-}"
[[ -z "${REPLACE}" || "${REPLACE}" == "--replace" ]] || fail "unknown option '${REPLACE}'"

ask_and_save() { # secret, what to ask for
  if secret_exists "${DEV_PROJECT}" "$1" && [[ "${REPLACE}" != "--replace" ]]; then
    echo "    $1 exists"
    return
  fi
  local value
  read -r -s -p "    Paste the $2 (it won't show), then press Enter: " value
  echo
  # Copying often brings spaces along, and EXPA would then refuse the sign-in.
  value="${value//[[:space:]]/}"
  [[ -n "${value}" ]] || fail "nothing was pasted."
  printf '%s' "${value}" | save_secret "${DEV_PROJECT}" "$1"
}

step "1. EXPA sign-in details (dev)"
ask_and_save expa-client-id "Application UID"
ask_and_save expa-client-secret "Secret"

step "2. Database addresses"
for name in database-url-app database-url-migrator; do
  secret_exists "${DEV_PROJECT}" "${name}" || fail "${name} is missing. Run infra/10-cloudsql.sh first."
  echo "    ${name} exists"
done

echo
echo "Done. Next: bash infra/40-cloud-run.sh"
