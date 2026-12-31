# infra/lib.sh — small helpers shared by the scripts numbered 10 to 50.
#
# Not a script: each one loads it after env.sh. It creates nothing by itself.
# shellcheck shell=bash

# Prints a step heading so the output is easy to follow.
step() {
  echo
  echo "==> $*"
}

fail() {
  echo
  echo "STOPPED: $*" >&2
  exit 1
}

# Stops early if a program is missing. Usage: need psql "brew install libpq"
need() {
  command -v "$1" >/dev/null 2>&1 || fail "'$1' isn't installed. Install it with: $2"
}

# Every script runs as the operator account (docs/access-and-ownership.md §3).
check_account() {
  need gcloud "brew install --cask google-cloud-sdk   (Cloud Shell already has it)"
  local account
  account="$(gcloud config get-value account 2>/dev/null)"
  [[ "${account}" == *"@${ORG_DOMAIN}" ]] ||
    fail "gcloud is signed in as '${account:-nobody}'. Run: gcloud auth login   and pick hello@${ORG_DOMAIN}"
  echo "Signed in as ${account}"
}

# Asks before doing something that matters. Anything except "yes" stops the script.
confirm() {
  local answer
  echo
  read -r -p "$* Type yes to continue: " answer
  [[ "${answer}" == "yes" ]] || fail "nothing more was changed."
}

# Letters and digits only, because passwords go inside a web-style address.
random_password() {
  openssl rand -hex 24
}

# --- Secrets -------------------------------------------------------------------------------
# Values always travel through a pipe: never as an argument, which other programs on the
# computer can see and the shell history keeps. Nothing here prints one.

secret_exists() { # project, name
  gcloud secrets describe "$2" --project="$1" >/dev/null 2>&1
}

read_secret() { # project, name
  gcloud secrets versions access latest --secret="$2" --project="$1"
}

# Saves what's piped in. Creates the secret, or adds a new version if it exists.
save_secret() { # project, name
  if secret_exists "$1" "$2"; then
    gcloud secrets versions add "$2" --project="$1" --data-file=- >/dev/null
    echo "    $2: new version saved"
  else
    # Kept in Sydney only, like all our data.
    gcloud secrets create "$2" --project="$1" --data-file=- \
      --replication-policy=user-managed --locations="${REGION}" >/dev/null
    echo "    $2: created"
  fi
}

# --- Permissions ---------------------------------------------------------------------------

# A new service account can take a minute to be known everywhere, so a grant that names it
# may fail at first. Tries for about a minute before giving up.
retry() {
  local attempt
  for attempt in 1 2 3 4 5 6; do
    if "$@" >/dev/null 2>&1; then
      return 0
    fi
    echo "    not ready yet, trying again (${attempt}/6)"
    sleep 10
  done
  "$@" >/dev/null # once more, showing the error this time
}

grant_on_project() { # project, member, role
  echo "    $1: $3 → ${2#*:}"
  retry gcloud projects add-iam-policy-binding "$1" --member="$2" --role="$3" \
    --condition=None --quiet
}

grant_on_secret() { # project, secret, member
  echo "    secret $2 → ${3#*:}"
  retry gcloud secrets add-iam-policy-binding "$2" --project="$1" --member="$3" \
    --role=roles/secretmanager.secretAccessor --quiet
}

grant_on_image_repo() { # member, role
  echo "    image repo: $2 → ${1#*:}"
  retry gcloud artifacts repositories add-iam-policy-binding "${IMAGE_REPO}" \
    --project="${PROD_PROJECT}" --location="${REGION}" --member="$1" --role="$2" --quiet
}

ensure_service_account() { # project, email, display name
  if gcloud iam service-accounts describe "$2" --project="$1" >/dev/null 2>&1; then
    echo "    $2 exists"
  else
    gcloud iam service-accounts create "${2%%@*}" --project="$1" --display-name="$3" --quiet
  fi
}
