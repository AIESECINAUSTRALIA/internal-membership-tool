# Deployment: how the app runs on Google Cloud

How the deployed app fits together, and which settings make it work. Written for someone
with no prior context. The reasons behind the choices are in
[`design/gcp-deployment.md`](design/gcp-deployment.md).

> **Status (2027-01-01): ready to set up, not deployed yet.** The code, scripts and deploy
> workflow are written and tested without Google Cloud. What's left is running them: see
> [Setting up dev](#setting-up-dev). Update this note when dev is live.

**On this page**
- [The parts](#the-parts) and [the environments](#environments)
- [Setting up dev](#setting-up-dev): the steps, in order
- [What is waiting for this](#what-is-waiting-for-this)
- [How a merge reaches dev](#how-a-merge-reaches-dev), and [when a deploy fails](#when-a-deploy-fails)
- [What makes the app deployable](#what-makes-the-app-deployable): settings that must not change by accident

---

## The parts

```
Browser
  │  https://members-dev.aiesecaustralia.org   (dev)
  │  https://members.aiesecaustralia.org       (prod)
  ▼
Firebase Hosting ── serves the frontend (static files built from frontend/)
  │
  │  forwards /api/** and nothing else
  ▼
Cloud Run "membership-tool-api" ── the backend (backend/Dockerfile, prod stage)
  │            └── at sign-in, asks EXPA who the person is
  ▼
Cloud SQL "membership-tool-db" ── Postgres 16, one database per environment
```

The browser only ever talks to one address. That keeps the sign-in cookie simple, and it's
why the frontend calls the API as `/api/...`, with no host name.

## Environments

| | dev | prod |
|---|---|---|
| Address | `members-dev.aiesecaustralia.org` | `members.aiesecaustralia.org` |
| Google Cloud project | `aiesec-au-mt-dev` | `aiesec-au-mt-prod` (also holds the database server and the images) |
| Gets new code | on every merge to `main` | from an approved release tag |
| Data | made-up demo data, plus the Tech Lead's own row so they can sign in | real, once the DEV-86 gate is met |
| EXPA | production | production |

**Why dev uses EXPA production** (Tech Lead, 2026-12-31): the production app is approved and
nobody has EXPA staging logins. The limits that come with it are in
[`auth.md`](auth.md), "EXPA backend setup".

---

## Setting up dev

Done once, by the Tech Lead. Each script explains itself at the top and is safe to run again,
so if one stops halfway, fix what it says and re-run it.

**You need**
- the `hello@aiesecaustralia.org` login (Google Cloud and Firebase)
- the EXPA production app's Application UID and Secret, in Bitwarden
- someone who can edit DNS in Cloudflare
- permission to merge to `main` on GitHub

**Never paste a secret** into chat, a ticket or a commit. The scripts ask for them in a hidden
prompt.

### Step 1. Push the branch, but don't merge yet

Merging starts the first deploy, which needs steps 2 to 4 done. If it does get merged early,
the deploy fails and nothing is harmed: finish the steps, then use "Run workflow" (step 5).

### Step 2. Open Cloud Shell

Go to [console.cloud.google.com](https://console.cloud.google.com), sign in as `hello@`, and
click the `>_` icon at the top right. It's a terminal in the browser with the tools already
installed.

```bash
git clone --branch <your branch> https://github.com/AIESECINAUSTRALIA/internal-membership-tool.git
cd internal-membership-tool
gcloud config get-value account      # must say hello@aiesecaustralia.org
```

If the first script says `cloud-sql-proxy` isn't installed, install it in Cloud Shell with:

```bash
mkdir -p ~/bin && export PATH="$HOME/bin:$PATH"
curl -fo ~/bin/cloud-sql-proxy https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/v2.28.4/cloud-sql-proxy.linux.amd64
chmod +x ~/bin/cloud-sql-proxy
```

A laptop works too, after `brew install --cask google-cloud-sdk`,
`brew install cloud-sql-proxy libpq` and `gcloud auth login`.

### Step 3. Run the scripts, in this order

> **Billing starts at the first script.** The database server costs roughly AU$17-22 a month,
> used or not ([`costs.md`](costs.md)). The script asks you to type `yes` first.

| | Command | What it does | It worked if |
|---|---|---|---|
| 1 | `bash infra/10-cloudsql.sh` | Database server, databases and users. Can take several minutes | It prints `roles OK` and `Done` |
| 2 | `bash infra/20-artifact-registry.sh` | A place for the backend's images | `Done` |
| 3 | `bash infra/30-secrets.sh` | Asks for the EXPA UID and Secret | `Done` |
| 4 | `bash infra/40-cloud-run.sh` | The backend and the migration job, with a stand-in image | The address it prints shows Google's "It's running!" page |
| 5 | `bash infra/50-wif-github.sh` | Lets GitHub deploy, without a password | `Done` |

Skip `45-seed-dev.sh` for now. It needs the tables that the first deploy makes.

`roles OK` also proves that dev's database users can't open prod's database. Note it in the
pull request.

### Step 4. Turn on Firebase Hosting

In the same terminal. The first command gives you a link to sign in with: use `hello@`.

```bash
npx firebase-tools@16.0.1 login --no-localhost
npx firebase-tools@16.0.1 projects:addfirebase aiesec-au-mt-dev
npx firebase-tools@16.0.1 hosting:sites:create membership-tool-firebase-dev --project aiesec-au-mt-dev
```

- **If it says you must accept the Firebase terms,** open
  [console.firebase.google.com](https://console.firebase.google.com) as `hello@`, choose to add
  Firebase to an existing Google Cloud project, and pick `aiesec-au-mt-dev`. Say no to Google
  Analytics. Then run the third command.
- **If the site name is taken,** use `aiesec-au-membership-dev`, and change it in
  `frontend/.firebaserc` and `frontend/src/test/firebaseConfig.test.ts`.
- The project will be on the "Blaze" plan, because it has billing. We expect to pay nothing
  for Hosting.

### Step 5. First deploy

Merge the pull request to `main`. On GitHub, open **Actions → deploy-dev** and watch it. To run
it by hand: **Actions → deploy-dev → Run workflow**.

It worked if every step is green, and:
- `https://membership-tool-firebase-dev.web.app/api/v1/health` shows `{"status":"ok"}`
- `https://membership-tool-firebase-dev.web.app` shows the sign-in page

**Signing in doesn't work yet.** It only works on the real address, after steps 6 to 8.

While you're here, open the browser's developer tools (Network tab) and check two things that
can't be tested on a laptop:
- `/api/v1/me` has the header `Cache-Control: private, no-store`. **If it doesn't, stop:**
  people's data could be cached.
- `/assets/missing.js` gives a 404.

### Step 6. Add the demo data and yourself

In Cloud Shell. This makes you an MC Director on dev, next to made-up people.

```bash
git switch main && git pull
bash infra/45-seed-dev.sh
```

It asks for your name and **the AIESEC email on your EXPA profile** (ending in `@aiesec.net`),
not the address you log in to EXPA with. Only add yourself: dev never holds other real
people's details.

### Step 7. Connect the web address

1. In the [Firebase console](https://console.firebase.google.com), open the project, then
   **Hosting**, then the site `membership-tool-firebase-dev`, and choose **Add custom domain**.
   Enter `members-dev.aiesecaustralia.org`.
2. Firebase shows one or more DNS records. In Cloudflare, add exactly those to
   `aiesecaustralia.org`, each set to **DNS only (grey cloud)**. With the orange cloud on,
   Firebase can't issue the security certificate. Don't touch any other record: they belong to
   the main website.
3. Wait until Firebase says **Connected**. It can take a few hours.

It worked if `https://members-dev.aiesecaustralia.org/api/v1/health` shows `{"status":"ok"}`.

### Step 8. Add the redirect addresses on EXPA

At [auth.aiesec.org/developers/oauth_applications](https://auth.aiesec.org/developers/oauth_applications),
edit the production app. Under Redirect URI, put these on separate lines, with no slash at the
end:

```
https://members-dev.aiesecaustralia.org/api/v1/auth/callback
https://members.aiesecaustralia.org/api/v1/auth/callback
```

You can do this step at any time, even first.

### Step 9. Sign in, and record the result

At `https://members-dev.aiesecaustralia.org`, go through this list. Record pass or fail with
the date in [`auth.md`](auth.md), "Checking the backend". No names, emails or ids.

- [ ] **Sign in with EXPA** ends on Home, as an MC member.
- [ ] Reload the page: still signed in. (The cookie gets through Firebase.)
- [ ] Save something, for example a tracking number. (The "came from our own site" check.)
- [ ] The `__session` cookie is `HttpOnly`, `Secure` and `SameSite=Lax`.
- [ ] Open the callback address from your browser history again: "expired" on the sign-in page.
- [ ] Sign out. The Back button shows no private page.
- [ ] Sign in a second time. (This time you're matched by EXPA id, not email.)

| If you see | Check |
|---|---|
| EXPA says the redirect address is invalid | Step 8: it must match letter for letter |
| `error=not_allocated` | The email you gave in step 6 isn't the one on your EXPA profile |
| `error=domain` | Your EXPA profile's AIESEC email doesn't end in `@aiesec.net` |
| `error=expa` | The UID or Secret is wrong (`bash infra/30-secrets.sh --replace`, then deploy), or your EXPA profile has no AIESEC email |
| `error=expired` straight after signing in | The cookie isn't getting through. It must be called `__session` |
| "Invalid request origin" when saving | `FRONTEND_ORIGIN` isn't exactly the site's address (`infra/40-cloud-run.sh`) |
| A 404 page from Google | The backend isn't deployed, or has a different name than in `frontend/firebase.json` |

**Two cases can't be checked live** with one account: an email from another domain, and
someone with no membership. The automated tests cover them. Write "tests only", not "passed".

### Step 10. Tidy up

- Update the status note at the top of this page, and "Live sign-in on the dev environment must
  still be verified" in `CLAUDE.md`.
- After a week, put the real price in [`costs.md`](costs.md).
- If you changed anything by clicking in a console, change the matching script too.

---

## What is waiting for this

| Waiting | For which step | Why |
|---|---|---|
| **DEV-80** (database and secrets) and **DEV-81** (dev and automatic deploys) can be closed | 3, 5, 7 | These steps are what the tickets ask for |
| **DEV-83** and MVP step 8.1 (live EXPA sign-in) | 9 | Can only be checked on an `https` address |
| **DEV-85** (monitoring), the dev part | 7 | There's nothing to watch yet |
| **DEV-84** (prod, releases, going back a version) | 9 | Prod copies what worked on dev, and only takes images already tested there |
| **DEV-85**, the prod part, and the **restore test** (DEV-65) | DEV-84 | They need prod |
| **DEV-86** (the checks before real people's data goes in) | DEV-84, DEV-85 | Real member data goes on prod only |
| **The daily EXPA sync**, and **DEV-91** on a deployed site | DEV-84 | Needs a token from the shared MC EXPA account, saved for prod |
| **DEV-88** (remove Supabase and Vercel) | DEV-84 | Only once the replacement is proven |
| **DEV-89** (runbook) | DEV-84, DEV-85 | It describes how the running system is looked after |

**DEV-83 needs a decision first.** It asks for someone other than the builder to sign in on
dev, against EXPA staging. But dev uses EXPA production, and only the Tech Lead's account may
be on it. The ticket's wording has to change before it can be accepted.

**Not waiting:** saving functions in Settings (MVP step 8.2), and anything else that only
needs a laptop.

---

## How a merge reaches dev

`.github/workflows/deploy-dev.yml` runs on every merge to `main`:

```
what changed? ─▶ tests ─▶ BACKEND: build ▶ scan ▶ push ▶ migrate the database ▶ release ▶ health check
                                                                                   │
                                                                                   ▼
                                                                       FRONTEND: build ▶ deploy
```

- **Only what changed is deployed.** A change to docs alone deploys nothing.
- **Any failure stops the steps after it.** The old version keeps running.
- **GitHub stores no password.** It proves to Google which repository and branch it is
  (`infra/50-wif-github.sh`). Only `main` can deploy.
- **The scan** looks for serious known security holes that have a fix. It runs before the
  workflow gets any access to Google.
- **Names come from `infra/env.sh`,** so nothing has to be set up in GitHub's settings.

## When a deploy fails

Open the failed run under **Actions** on GitHub and find the red step.

| Red step | What it means | What to do |
|---|---|---|
| The checks | A test or lint fails on `main` | Fix it in a pull request |
| Scan the image | A package has a known hole with a fix | Run it again first: the build picks up new system fixes. If it names a Python package, update it with `uv lock --upgrade-package <name>` |
| Sign in to Google Cloud | Google refused | Was it run from `main`? Run `infra/50-wif-github.sh` again |
| Push the image | No access to the image store | Run `infra/40-cloud-run.sh` and `infra/50-wif-github.sh` again |
| Migrate the database | The migration failed. **Nothing was changed**, and the old code still runs | Read the job's log (the link is in the output). Fix it in a new pull request ([`database-changes.md`](database-changes.md)) |
| Release the new code | The new version didn't start, so the old one is still serving | Read the log. Often a missing setting: add it to `infra/40-cloud-run.sh` and run that |
| Check it answers | Released, but not answering | Go back a version (below) |
| Deploy to Firebase Hosting | The backend is new and the frontend is old | Run it again |

**A run says "cancelled"?** Several merges came close together, and GitHub only keeps the
newest one waiting. Use **Run workflow**, which deploys everything.

**Going back a version:** revert the pull request on GitHub and merge the revert. That deploys
the old code again. It does **not** undo a migration, which is why every migration has to work
with the code before it.

---

## What makes the app deployable

### The backend image has two versions

`backend/Dockerfile` builds a different image for each use:

| | `dev` stage | `prod` stage |
|---|---|---|
| Used by | `make up` | Cloud Run |
| Reloads when code changes | yes | no |
| Test tools (pytest, mypy, ruff), tests and scripts | included | left out |
| Runs as | root | `app`, a user that can't change the code |
| Port | 8000 | whatever Cloud Run puts in `$PORT` |

To try the deployed version on a laptop, with `make up` running:

```bash
docker build --target prod -t membership-tool-api:local backend
docker run --rm --env-file .env --network internal-membership-tool_default \
  -p 9000:8080 membership-tool-api:local
curl localhost:9000/api/v1/health      # {"status":"ok"}
```

### Two settings must hold the exact public address

On a deployment, `APP_BASE_URL` and `FRONTEND_ORIGIN` are both the site's address, for
example `https://members-dev.aiesecaustralia.org`. Three things depend on them:

| What | If the setting is wrong |
|---|---|
| The address EXPA sends people back to | EXPA refuses the sign-in |
| Whether the cookie is marked `Secure` (only when the address starts with `https://`) | The cookie is less protected |
| The check that a change came from our own site | Every save fails with 403 "Invalid request origin" |

### The cookie must be called `__session`

Firebase Hosting removes every other cookie before forwarding a request. The app already
uses this name. A second cookie would work on a laptop and vanish on a deployment.

### API answers are never cached

Firebase Hosting has a cache in front of the API. Every `/api` answer says
`Cache-Control: private, no-store`, so one person's data is never kept and shown to
someone else (`backend/app/main.py`).

### The health check is `/api/v1/health`

It answers `{"status": "ok"}` when the API is running, without checking the database. It
isn't called `/healthz`, the usual name, because Cloud Run reserves some paths ending in
`z` ([known issues](https://docs.cloud.google.com/run/docs/known-issues)).

### The app's database user has limited rights

It can read and write rows, but can't change tables or edit the audit log. See
[`data-model.md`](data-model.md), "Database roles".

---

## The Firebase Hosting rules

They are in `frontend/firebase.json`. JSON can't hold comments, so the reasons are here.
`frontend/src/test/firebaseConfig.test.ts` fails if a rule is dropped by mistake.

| Rule | Why |
|---|---|
| `/api/**` goes to Cloud Run, listed first | Firebase uses the first rule that matches |
| Everything else except `/assets/**` gets `index.html` | The frontend decides which page to show. Without this, refreshing `/tracking` would be a 404. A missing asset should be a 404, not the home page |
| Pages: `no-cache` | The browser checks for a new version each time, so nobody is stuck on an old release |
| `/assets/**`: kept for a day | These file names change whenever their content does, so a year would be usual. A day limits the harm if a browser remembers a missing file |
| No caching rule for `/api` | It might replace the API's own `no-store` |

**Security headers**, sent with every page:

| Header | What it stops |
|---|---|
| `Strict-Transport-Security` | Opening the site over plain `http` |
| `X-Content-Type-Options` | Browsers guessing a file's type and running it as a script |
| `Referrer-Policy` | Sending our page addresses to other sites |
| `X-Frame-Options`, and `frame-ancestors` below | Other sites showing ours inside a frame to trick people into clicking |
| `Content-Security-Policy` | Loading scripts, or sending data, anywhere but our own site |

Two exceptions in the `Content-Security-Policy`:
- `style-src 'unsafe-inline'`: Material UI adds its styles while the app runs.
- `data:` for fonts and images: the build puts very small files straight into the CSS.

**If you add something from another site** (a map, a font, an analytics script), the browser
will block it on a deployment but not on your laptop. Add its address to the policy, or
better, host the file ourselves.

**Which site it deploys to:** `frontend/.firebaserc` links the name `app` to the Hosting
site `membership-tool-firebase-dev`. There is no default project on purpose: a deploy has to
say `--project dev`.
