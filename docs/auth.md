# Authentication (sign in with an EXPA account)

How people sign in to the Membership Tool, how the backend knows who they are, and the
one-time setup needed to make it work. Written for someone with no prior context.
Spec: §9 (Authentication) and §2A.3 (Sign in).

---

## The short version

- People sign in with their **EXPA account**, not directly with Google or
  Supabase. EXPA handles authentication; our backend handles the OAuth code
  exchange and creates its own session.
- The backend asks EXPA GIS for `currentPerson { id aiesec_email }`. It first
  matches `person.expa_id`, falling back to an exact, case-insensitive
  `aiesec_email` match for an unlinked person.
- A matched person with an active membership can sign in. An unmatched,
  anonymised or unallocated person gets no session and is redirected to
  `/sign-in?error=not_allocated`, which shows the spec §2A.3 message. Every
  other failed sign-in also redirects to `/sign-in?error=<reason>`.
- The browser gets a 12-hour, server-side session through an HttpOnly
  `__session` cookie. EXPA tokens are discarded after the identity lookup.

## The flow

```text
Browser                    Our API (FastAPI)                 EXPA / GIS
   |                              |                               |
   | GET /api/v1/auth/login       |                               |
   |----------------------------->|                               |
   |                  create pending session + OAuth state         |
   |<----- __session cookie (pending) + redirect to EXPA --------|
   |------------------------------------------------------------->|
   |                       EXPA sign-in                            |
   |<---------------- redirect to /api/v1/auth/callback ----------|
   |                              |                               |
   | callback: code + state       |                               |
   |----------------------------->|                               |
   |                   validate cookie + consume state             |
   |                              |---- exchange code ------------>|
   |                              |<--- access token --------------|
   |                              |---- currentPerson query ------>|
   |                              |<--- id + aiesec_email ---------|
   |                   match person + active membership            |
   |                   discard EXPA token                          |
   |                   rotate session token + write audit          |
   |<---- __session cookie + redirect to FRONTEND_ORIGIN ----------|
   |                              |                               |
   | GET /api/v1/me (cookie)      |                               |
   |----------------------------->|                               |
   |<--- person, memberships, permissions ------------------------|
```

The pending token (in the cookie) and the OAuth state are separate random
values. Only their SHA-256 hashes are stored. Both must match before the
callback can continue, and the state is consumed before contacting EXPA so
the same callback cannot be replayed.

**One cookie, `__session`, for both stages.** During sign-in it holds the
pending token; a successful callback replaces it with the active session
token. Firebase Hosting forwards only a cookie with exactly this name to
Cloud Run and strips the rest, so a separate pending cookie would never reach
the callback on a deployment. A pending token in `__session` can't be used to
call the API: `get_valid_session` only accepts rows linked to a person.
Starting a new sign-in revokes the active session the cookie held before.

Where the code lives:

| Piece | File |
|---|---|
| OAuth login, callback, logout and `/me` | `backend/app/api/v1/auth.py` |
| EXPA OAuth exchange and GIS identity lookup | `backend/app/core/auth.py` |
| Pending, active and revoked sessions | `backend/app/core/sessions.py` |
| Cookie authentication and current actor | `backend/app/api/deps.py` |
| Session database model | `backend/app/models/user_session.py` |
| EXPA identity on the local person | `backend/app/models/person.py` |
| Origin validation and CORS | `backend/app/main.py` |
| Permissions returned by `/me` | `backend/app/core/resolved_permissions.py` |
| Sign-in audit entry | `backend/app/core/audit.py` |
| OAuth and session configuration | `backend/app/config.py` |
| Frontend authentication mode | `frontend/src/api/authMode.ts` |
| EXPA sign-in, sign-out and `/me` mapping | `frontend/src/api/expaSession.ts` |
| Cookie-based HTTP requests | `frontend/src/api/http/httpApi.ts` |
| Session-expiry notifications | `frontend/src/api/sessionEvents.ts` |
| Signed-in person and session state | `frontend/src/auth/AuthProvider.tsx` |
| Sign-in pages | `frontend/src/pages/SignInPage.tsx`, `frontend/src/admin/AdminSignInPage.tsx` |
| Callback error messages | `frontend/src/auth/signInErrors.ts` |
| Returning to the Admin console after sign-in | `frontend/src/auth/returnTo.ts`, `frontend/src/auth/ResumeSignIn.tsx` |
| Sign-out with error handling | `frontend/src/auth/useSignOut.ts` |
| Choosing the mock or real API | `frontend/src/api/index.ts` |
| Local dev sign-in (laptop only) | `backend/app/api/v1/dev_auth.py`, `frontend/src/api/devSession.ts`, `frontend/src/auth/DevPersonaList.tsx` |
| Frontend route guards | `frontend/src/auth/guards.tsx`, `frontend/src/admin/guards.tsx` |
| No caching of API responses | `backend/app/main.py` (`no_shared_caching`) |
| Local API proxy | `frontend/vite.config.ts` |

## Design decisions (and why)

**EXPA OAuth, not our own password system.** EXPA authenticates the member.
The Membership Tool never asks for or stores their EXPA password. Our backend
only exchanges the authorization code and retrieves the identity needed to
match the member to our database. The OAuth application must be registered
with AIESEC, using an HTTPS callback URL.

**Why our own session instead of keeping EXPA tokens.** EXPA tells us who
the person is; our database decides what they can access. After retrieving
the EXPA ID and email, the backend discards the access token. The browser
uses our own session cookie for subsequent requests. That means EXPA tokens
do not need to be stored in local storage, sent with every API request or
persisted in PostgreSQL. Logout can revoke our session immediately.

**Why the EXPA ID comes before email.** Email addresses can change. A
stable EXPA ID is a better long-term identity key. On the first sign-in,
an unlinked person can be matched by their AIESEC email, provided they have
an active membership. The backend then saves `person.expa_id`. On later
sign-ins, that ID takes precedence. An already-linked person is not
reassigned just because EXPA reports a different email.

**The backend enforces the email domain.** `ALLOWED_EMAIL_DOMAINS` defaults
to `aiesec.net` and accepts comma-separated domains. The match is exact:
`x@notaiesec.net` and `x@aiesec.net.evil.com` are not accepted. This check
happens when EXPA returns the identity during sign-in, not through a
frontend account-picker hint.

It runs **once, at sign-in**, not on every request. Removing a domain from
`ALLOWED_EMAIL_DOMAINS` therefore does not end sessions that already exist:
they run out within `SESSION_TTL_HOURS` (12 by default). To cut someone off
immediately, revoke their rows in `user_session`.

**An `ANONYMISED` person can never sign in.** The callback rejects an
anonymised record even when the EXPA ID matches. The anonymisation workflow
must also clear `person.expa_id` when that workflow is implemented.

**An `INACTIVE` (deactivated) person can't sign in either, and gets a 401.** Both
statuses are in `SIGN_IN_BLOCKED` (`backend/app/models/person.py`). The callback treats
them as "not allocated", and `get_current_user` (`backend/app/api/deps.py`) answers an
existing session with 401 "Account is unavailable". The status is checked on every
request, so this takes effect even for a session that is still open.

**Deactivating and unlinking both revoke the person's sessions.** The Admin console's
*Deactivate* and *Unlink EXPA* call `revoke_sessions_for_person`
(`backend/app/core/sessions.py`), which marks every open session revoked in the same
transaction as the change. The person is signed out everywhere at once, instead of
waiting up to `SESSION_TTL_HOURS`.

**Unlinking and re-linking.** *Unlink EXPA* (`POST /api/v1/people/{id}/unlink-expa`) clears
`person.expa_id` and revokes sessions. It does not stop the person being matched again:
the next EXPA sign-in finds an unlinked person by their AIESEC email and links that
EXPA account. So **to fix a wrong match, correct the person's email first, then unlink.**
Unlinking first would re-link the same wrong account at the next sign-in. Editing the
email of a linked person doesn't change who signs in, because the EXPA ID is matched
first. The audit entry (`person.unlink_expa`) records only that the link was removed,
never the EXPA ID. Admin guide: `docs/admin-guide/02-people-and-memberships.md`.

**No allocation means no authenticated session.** The callback requires
both a matching local person and at least one active membership. If either
is missing, it issues no session cookie and redirects to
`/sign-in?error=not_allocated`. This is different from the old Supabase
flow, where `/me` could return a successful response with `person: null`.
It lands on the sign-in page rather than `/not-allocated` because that
page's route guard needs a signed-in user.

**A failed callback always ends on a frontend page.** The callback is a page
the browser visits, not an API call, so it never answers with JSON. Each
failure redirects to `{FRONTEND_ORIGIN}/sign-in?error=<reason>`, and
`SignInPage` shows a message for it:

| `error=` | Meaning |
|---|---|
| `denied` | The person cancelled on EXPA's page |
| `expired` | Missing, wrong or already-used state or pending cookie |
| `expa` | EXPA could not be reached, or answered badly |
| `domain` | The EXPA email is not in `ALLOWED_EMAIL_DOMAINS` |
| `not_allocated` | No matching person, anonymised, or no active membership |

The reasons are listed in `SignInError` (`backend/app/api/v1/auth.py`) and
`SIGN_IN_ERRORS` (`frontend/src/auth/signInErrors.ts`); keep the two in sync.
If the attempt started on the Admin console's sign-in page, the frontend shows
the message there instead (see "Returning to the Admin console" below).

**Permissions still come from the server.** `/me` returns the union of
(resource, action, scope) grants across the person's active memberships,
keeping the widest scope when two grants overlap (spec section 3.2).
For example, LCVP oGV plus Team Leader BD gives `membership:edit` at
`function`, not `team`. `resolve_permissions` reads the
`BASELINE_PERMISSION_MATRIX` in `backend/app/core/permissions.py`.
An ended or future membership grants nothing. Frontend visibility is only
a convenience; feature endpoints enforce permissions again on the backend.

**Why sessions are stored in PostgreSQL.** `user_session` contains a
SHA-256 hash of the session token, an optional person ID, a pending OAuth
state hash, creation and expiry timestamps, and an optional revocation
timestamp. Raw tokens and state values are never stored. A pending OAuth
session lasts one hour. After successful sign-in, the token is rotated and
the authenticated session lasts 12 hours by default, without sliding
renewal. The `__session` cookie uses HttpOnly, SameSite=Lax and Path=/.
It is also `Secure` whenever `APP_BASE_URL` is `https://` (every
deployment). Locally over plain http it isn't, because Safari drops
`Secure` cookies on `http://localhost`.

**Old sessions are cleaned up automatically.** Every `GET /auth/login`
first deletes expired and revoked rows (`purge_stale_sessions`), and a
failed callback deletes its own pending row. No scheduled job is needed,
and the table can't grow without bound even if someone calls the login URL
in a loop: pending rows expire after an hour. `expires_at` is indexed for
this. When the anonymisation workflow is built (Phase 2), it must also
delete the person's `user_session` rows.

**Each successful sign-in is written once to `audit_log`.** The callback
uses `record_audit` with action `auth.sign_in`, the local person ID and
`{"allocated": true}`. The identity link, authenticated session and audit
entry are committed together. Calling `/me` repeatedly does not create
more sign-in entries. The audit entry contains no email, OAuth code or
session token.

**Refused sign-ins are audited too, but only after EXPA has confirmed who the
person is** (spec open question 17). A refused sign-in writes `auth.sign_in`
with `{"allocated": false, "reason": ...}`:

| `reason` | `resource_id` / `actor_person_id` |
|---|---|
| `domain` (email outside `ALLOWED_EMAIL_DOMAINS`) | none |
| `not_allocated`, no person row or anonymised | none |
| `not_allocated`, person exists but has no active membership | the person's id |

The email is never stored. An anonymised person's id is left out so the record
gains no new linked activity. Cancelled, expired-state and EXPA-error failures
are **not** audited: anyone can trigger those in a loop without an EXPA
account, and the audit log is permanent and append-only, so auditing them
would let a script fill it.

**Origin validation protects write requests.** Browsers attach cookies
automatically, even to requests another website triggers, so a
cookie-based session needs CSRF protection. For methods other than GET,
HEAD and OPTIONS, the backend requires an `Origin` header matching either
`FRONTEND_ORIGIN` or `APP_BASE_URL`, compared without a trailing slash and
case-insensitively. A mismatch or missing Origin gets 403. Locally these
are two different origins (Vite on :5173, the API on :8000). Deployed,
Firebase serves both from one domain, so they are the same.

**No backend sign-in stub.** API authentication requires a valid local
session cookie. The backend no longer trusts Supabase JWTs or the old
`X-Actor-Email` development header. `get_current_actor` still resolves the
person's active memberships and enforces the existing permission model.

**API responses are never cached.** Every `/api` response carries
`Cache-Control: private, no-store` (`no_shared_caching` in
`backend/app/main.py`). Firebase Hosting's CDN sits in front of the API on GCP
and may cache forwarded responses. Without this header, one person's `/me`
could be served to someone else.

**Session expiry and logout.** Expired or revoked sessions get 401.
`POST /api/v1/auth/logout` revokes the current session and clears the
`__session` cookie. The frontend clears the signed-in person after a
successful logout, and the route guards send them back to sign-in. If the
logout request fails, the person is still signed in, so the frontend says so
("We could not sign you out") and stays where it is, rather than pretending
(`frontend/src/auth/useSignOut.ts`).

When a real HTTP API request gets a 401, `api/sessionEvents.ts` notifies
`AuthProvider`, which checks `/me` again. If the session is no longer valid,
the provider clears the signed-in person and the guards send them back to
sign-in. Overlapping notifications are grouped so that several failed
requests don't all start their own `/me` check. A 403 does not trigger this:
the person is still signed in, but doesn't have permission to perform
that action.

There is no background polling or client-side session timer. An expired or
revoked session is picked up on the next backend request or when the app
loads again. The backend enforces expiry and revocation on every protected
request, regardless of what the frontend is currently showing.

## EXPA backend setup

The backend reads these settings from `backend/app/config.py`. The
repository-root `.env.example` lists the corresponding environment
variables.

| Variable | Purpose |
|---|---|
| `EXPA_AUTH_URL` | EXPA OAuth service URL |
| `EXPA_GRAPHQL_URL` | GIS GraphQL endpoint |
| `EXPA_CLIENT_ID` | Registered OAuth application ID |
| `EXPA_CLIENT_SECRET` | OAuth client secret, backend only |
| `APP_BASE_URL` | Public URL of the API, used to build the callback URL; `https://` turns on Secure cookies |
| `SESSION_TTL_HOURS` | Fixed session lifetime, default 12 |
| `ALLOWED_EMAIL_DOMAINS` | Exact permitted email domains |
| `FRONTEND_ORIGIN` | Where the browser app runs: allowed by CORS and the Origin check, and where sign-in redirects to |

The callback URL is built as:

`{APP_BASE_URL}/api/v1/auth/callback`

**Register the exact HTTPS callback URL with EXPA.** EXPA only accepts
`https://` redirect URIs, so `http://localhost:8000/api/v1/auth/callback`
can't be registered. **Live EXPA sign-in is tested on `members-dev`, not on a
laptop.** Local development uses mock sign-in, or the local dev sign-in below to
use the real backend. The local HTTP defaults are
only for the mocked tests. The OAuth client ID ("Application UID") and
secret come from the developer applications registered in DEV-77, and live
in the shared Bitwarden collection.

| Environment | EXPA | `EXPA_AUTH_URL` | `EXPA_GRAPHQL_URL` |
|---|---|---|---|
| dev and prod | production app, created on `expa.aiesec.org` | `https://auth.aiesec.org` | `https://gis-api.aiesec.org/graphql` |

The app needs both redirect URIs registered, one per environment. If a sign-in is refused on
EXPA's own page, check that first.

**Why dev uses EXPA production too** (Tech Lead, 2026-12-31). The plan was EXPA staging, but
nobody has staging logins and the production app is approved. Limits that come with this:

- **Only the Tech Lead's own `person` row goes on dev.** Dev never holds other real people's
  details.
- **`ALLOWED_EMAIL_DOMAINS` stays `aiesec.net`.** People may log in to EXPA with a personal
  address such as Gmail. That's fine: we match EXPA's `aiesec_email`, not the address they
  typed. Never add `gmail.com`: we don't collect personal emails (spec §4.1).
- **dev and prod share one client secret for now.** Before anyone else can read dev's
  secrets, register a separate EXPA app for dev.

EXPA staging (`https://auth-staging.aiesec.org`, `https://staging-jruby.aiesec.org/graphql`)
is a separate system with its own accounts. Its credentials don't work on production, or the
other way round.

Keep secrets in the organisation's approved secret store. Do not put
`EXPA_CLIENT_SECRET` in a `VITE_` variable, a commit, a PR description
or a frontend bundle.

The intended deployment uses Firebase Hosting with `/api` routed to
Cloud Run. That routing and `APP_BASE_URL` must agree before real
browser sign-in can be tested.

## Checking the backend

| Try | Expect |
|---|---|
| `GET /api/v1/me` without a cookie | 401 |
| `GET /api/v1/auth/login` without EXPA credentials | 503 |
| OAuth callback with missing or wrong state | 302 to `/sign-in?error=expired` |
| OAuth callback with a disallowed email domain | 302 to `/sign-in?error=domain` |
| OAuth callback for a person with no active membership | 302 to `/sign-in?error=not_allocated`, no session |
| Valid OAuth callback for an allocated person | Session cookie and 302 to `FRONTEND_ORIGIN` |
| Reuse a consumed OAuth state | 302 to `/sign-in?error=expired` |
| Request with an expired or revoked session | 401 |
| POST with a missing or incorrect Origin | 403 |
| Logout with a valid session | Session revoked; cookie cleared |
| Any `/api` response | `Cache-Control: private, no-store` |
| `GET /api/v1/auth/login` | exactly one cookie, `__session` |

Backend tests stub the EXPA provider, so they do not require live
credentials. Run `uv run pytest -q` from `backend/`. A passing suite
does not prove that EXPA's live OAuth endpoints, GIS URL, registered
redirect or deployed proxy routing have been configured correctly.

### Live results

Checked on dev (`members-dev.aiesecaustralia.org`) against EXPA production, by the Tech Lead,
on 2027-01-01:

| Check | Result |
|---|---|
| Sign in with EXPA | Pass |
| Reload the page: still signed in | Pass |
| Save a tracking number | Pass |
| Open a used callback address again: "expired" | Pass |
| Sign out, then sign in again | Pass |
| `__session` cookie is `HttpOnly`, `Secure`, `SameSite=Lax` | Pass |
| `/api/v1/me` is `Cache-Control: private, no-store` | Pass |
| Sign out, then the Back button shows no private page | Pass |
| Another email domain, or no current membership | Automated tests only |

### Signing out

**Staying signed in:** reloading or closing the page doesn't sign anyone out. Our session
lasts until it expires (`SESSION_TTL_HOURS`) or they choose **Sign out**.

**Sign out** ends two sessions (Tech Lead decision, 2027-01-01):

1. **Ours**, with `POST /api/v1/auth/logout`. If this fails, the person stays signed in and sees
   an error.
2. **EXPA's**. The sign-in page shows "Signing you out…" and the whole page goes to
   `GET /api/v1/auth/expa-sign-out`, which forwards to EXPA's own sign-out page
   (`/users/sign_out`). EXPA sends the browser back to our site, and the sign-in page appears.

Without the second step, "Sign in with EXPA" would let the next person at the same computer in as
them, without a password. It also signs them out of other AIESEC sites that use the same EXPA login
in that browser.

The code is `frontend/src/auth/LeavingForExpa.tsx`. EXPA always returns people to the main site, so
for someone leaving the Admin console we write that down first, and `ResumeSignIn.tsx` takes them
back to `/admin/sign-in`.

**If EXPA shows an error page (500),** the person was already signed out of EXPA, for example because
they signed out on another AIESEC site. They are signed out of our app too. The Back button returns
to our sign-in page. We can't prevent this: browsers don't let us check whether someone is signed in
to EXPA.

**Use a different account** appears on the sign-in page after a failed sign-in, for someone whose
browser picked the wrong EXPA account. It makes the same trip to EXPA and back
(`frontend/src/auth/UseDifferentAccount.tsx`). The normal sign-in page doesn't show it: if you find
yourself in someone else's account, choose **Sign out**.

**If this stops working,** check EXPA's side first. Its developer guides mention neither the sign-out
address nor that it sends people back to us: we found both by trying them on dev (2027-01-02). If
EXPA stops sending people back, the earlier version did this in a small window that closed itself
(PRs #41 and #42). If someone used EXPA's Google button, Google may still remember them too.

## Mock mode vs real sign-in

`VITE_AUTH_MODE` (frontend) picks how sign-in works:

| Value | What you get | Needs |
|---|---|---|
| `mock` | The development "Sign in" button and the `?as=` personas (`docs/frontend.md`). No EXPA, no backend. **Default for the dev server and tests.** | nothing |
| `expa` | "Sign in with EXPA", checked by `GET /api/v1/me` using the backend's session cookie. **Always used in production builds** (`npm run build`). | A configured EXPA application and the backend running |
| `dev` | The real backend, signed in as a seeded person picked from a list. See "Local dev sign-in" below. **Laptop only.** | The backend running with `DEV_LOGIN_ENABLED=true` |

When `VITE_AUTH_MODE` is unset, `frontend/src/api/authMode.ts` picks by build type.
Production builds always use `expa`, even if `VITE_AUTH_MODE=mock` is set
explicitly (spec §2A.3: the placeholder must be off in any deployed environment).
There is no fallback to mock sign-in if the backend or EXPA is unavailable.

In `expa` mode **who you are and what you may do** are real. The membership-summary
methods, the LCs/terms/teams in the reference data, Profile's custom fields and
position history, and the Admin console's People and Memberships methods come
from the real backend. Features whose endpoints are not wired up yet still
come from the mock (see `docs/frontend.md`, "Real sign-in"). Where that mock data
can't load for a real user, the page shows an error message rather than spinning.

The mock lives only in the browser and cannot issue a valid backend session.
The backend accepts only its own server-side session cookie, so mock mode can
never grant real access (spec §2A.3).

### Local dev sign-in

**What it's for.** Mock mode never touches the backend, and EXPA sign-in gives
you one account (and can't come back to localhost, see above). To try a feature
against the real backend as an LCVP, then an LCP, then an MCVP, sign in as
seeded people instead.

**Turning it on.** In your local `.env`:

```
DEV_LOGIN_ENABLED=true
VITE_AUTH_MODE=dev
```

Then `make down && make up`, open http://localhost:5173/sign-in, and pick a
person. Sign out to pick someone else. The list shows everyone who could sign in
through EXPA: active, not anonymised, with an active membership.

**How it works.** `POST /api/v1/auth/dev-login {email}` checks the same rules as
the EXPA callback (it skips only the email-domain check), then creates an
ordinary session: same `__session` cookie, same lifetime, an `auth.dev_login`
audit entry. `GET /api/v1/auth/dev-personas` lists who you can pick. A person
with no `expa_id` gets a placeholder `dev-<person id>`, because every request
finds its person by `expa_id`. A real EXPA sign-in then no longer matches that
person by email; *Unlink EXPA* in the Admin console clears it.

**Why it can't reach a deployed site.**

1. Off by default. With it off, both endpoints answer 404.
2. The backend **refuses to start** with `DEV_LOGIN_ENABLED=true` unless
   `APP_BASE_URL` and `FRONTEND_ORIGIN` are both localhost (`localhost`,
   `127.0.0.1` or `::1`, checked on the parsed host name, so
   `localhost.evil.com` doesn't count). Deployments always have https
   addresses, so they can't run it (`check_dev_login_is_local` in
   `backend/app/config.py`).
3. Production frontend builds always use `expa`, whatever `VITE_AUTH_MODE` says.

Only ever use it with seeded people. Dev never holds real member data.

## Frontend sign-in and session handling

The frontend uses `api/expaSession.ts` to wrap the underlying `Api`
implementation. It replaces only the authentication methods, leaving the
membership, reference data, Profile and Admin methods to the underlying API.

- **Sign in:** `signIn()` navigates the browser to `/api/v1/auth/login`.
  This is a browser navigation, not a `fetch` call: the backend redirects
  the browser to EXPA, and EXPA redirects it back to the backend's callback.
  The frontend does not exchange the authorization code or handle EXPA tokens.
- **Who is signed in:** `getMe()` calls `GET /api/v1/me` with
  `credentials: 'same-origin'`. The browser sends the session cookie
  automatically. A 401 means there is no valid session and returns `null`.
  Other failures are reported to the sign-in page rather than being treated
  as a successful sign-in.
- **Sign out:** `signOut()` sends `POST /api/v1/auth/logout` with the
  session cookie. The backend revokes the session and clears the cookies.
  The provider clears its signed-in person after the request succeeds.

`AuthProvider` loads `/me` when the app starts. This is also how it picks up a
successful EXPA sign-in: the callback sends the browser back to the app, the
app loads again, and `/me` identifies the new session. There is no frontend
OAuth callback handler, token refresh process or authentication SDK.

The provider holds the `Me` payload for the whole app. Navigation, route
guards and page actions are derived from that payload, so the frontend uses
the same permissions that the backend resolved. This does not replace the
backend's permission checks on individual requests.

Each position in the `/me` response comes with its settings from the
`position` table: rank, level and the president exception, which admins edit
on the Positions & functions screen, plus `presidential`, `homeChartScope` and
`holdsTeam`, which the backend still derives from the key until the
schema-alignment ticket adds them as columns (`position_payload` in
`backend/app/repositories/membership.py`). So a position an admin adds works
for sign-in, the guards and the Home chart straight away. Only if a position
arrives without settings (an older backend) is it looked up by key in the
frontend's local list, and an unknown key gets the most restrictive defaults.
Sign-in stays one backend call (`/me`), so a broken reference-data endpoint
does not prevent someone signing in.

### Returning to the Admin console

The Admin console has its own sign-in page, `/admin/sign-in` (spec §2A.2). It
uses the same EXPA sign-in, and then the same permission check as typing the
address: only someone whose positions grant `admin_console:view` sees the
console. Everyone else who signs in there gets "You don't have access to the
admin console".

The backend's callback always sends the browser back to `/`, because it doesn't
know which page the sign-in started from. So before leaving for EXPA, the admin
page writes `/admin` to `sessionStorage` (`auth/returnTo.ts`), and
`ResumeSignIn` reads it when the browser comes back:

- **Signed in:** it goes to `/admin`. The main app's Home shows for a moment
  first.
- **Sign-in failed:** the backend sent the browser to `/sign-in?error=...`.
  `ResumeSignIn` forwards that to `/admin/sign-in?error=...`, so the message
  appears on the page the person started from.

The stored value is only ever a path inside the app: anything starting with `//`
or `/\` (which browsers treat as another website) is refused. It is used once,
belongs to one tab, and is cleared whenever someone signs in from the main
page. If storage is blocked (a strict private window), sign-in still works:
the person just lands on `/`.

## Same-origin API requests

All frontend API requests use relative `/api` URLs. The browser sends them
to the same origin that served the frontend, and the hosting layer forwards
them to the backend:

| Environment | Browser origin | Where `/api/**` goes |
|---|---|---|
| Local (native) | `http://localhost:5173` | Vite proxy → `http://localhost:8000` |
| Local (Docker Compose) | `http://localhost:5173` | Vite proxy → `http://backend:8000` |
| Dev | `https://members-dev.aiesecaustralia.org` | Firebase Hosting → dev Cloud Run service |
| Prod | `https://members.aiesecaustralia.org` | Firebase Hosting → prod Cloud Run service |

The Vite development proxy is configured in `frontend/vite.config.ts`.
`API_PROXY_TARGET` can override its target when needed; Docker Compose sets
it automatically. It is a development-server setting, not a browser setting.

On a deployment, `FRONTEND_ORIGIN` and `APP_BASE_URL` are the same public
origin. Firebase serves both the frontend and `/api`, and the backend's
cookies are marked Secure because the public URL uses HTTPS.

There is no `VITE_API_URL` to configure per environment. The same production
frontend build can be served on dev and prod, with the hosting layer
forwarding requests to the appropriate backend.

See `docs/local-development.md` for running the local stack, and
`docs/design/gcp-deployment.md` for the deployment
design.

## Checking it works

The frontend tests use a fake backend and a fake browser navigation, so
they do not need EXPA credentials or a running API. The backend tests
exercise the OAuth exchange and session handling with a stubbed EXPA
provider.

| Try | Expect |
|---|---|
| Open the app without a valid session | the sign-in page |
| Select "Sign in with EXPA" | the browser visits `/api/v1/auth/login` and is redirected to EXPA |
| Sign in with an allowed EXPA account that has an active membership | Home |
| EXPA account with no matching person row, or no active membership | sign-in page with the fixed not-allocated message |
| EXPA account outside the allowed email domains | sign-in page with the AIESEC account message |
| Cancel sign-in on EXPA | sign-in page with the cancellation message |
| Return with missing or expired OAuth state | sign-in page with the expired-attempt message |
| Use the app after the session expires or is revoked | next protected request gets 401, and the app returns to sign-in |
| Attempt an action without permission | 403; the person remains signed in |
| Profile menu → Sign out | session revoked, back on sign-in |
| Sign out while the backend refuses (e.g. wrong `FRONTEND_ORIGIN`) | "We could not sign you out", still signed in |
| `/admin/sign-in` → "Sign in with EXPA", as an admin | back on the Admin console |
| `/admin/sign-in` → "Sign in with EXPA", without `admin_console` | "You don't have access to the admin console" |
| `/admin/sign-in`, sign-in refused | the error on the admin sign-in page |
| Production build with `VITE_AUTH_MODE=mock` | real EXPA sign-in, not the development placeholder |

If `/auth/login` answers **503**, the backend's `EXPA_CLIENT_ID` or
`EXPA_CLIENT_SECRET` is not configured. Check the backend environment,
not the frontend: the browser does not need either credential.

If the browser returns to sign-in with `error=expired`, check that the
registered callback URL, public API origin and cookie handling agree.
If it returns with `error=expa`, check the backend's EXPA OAuth and GIS
configuration.

Frontend checks (from `frontend/`):

- `npm run lint`
- `npx tsc --noEmit`
- `npm run test`
- `npm run build`

The authentication tests are in `src/test/expaSession.test.tsx` and
`src/test/authMode.test.ts`. Cookie-based HTTP requests and 401 notifications
are covered in `src/test/httpApi.test.ts`.

A passing test suite does not prove that live EXPA sign-in works. Before
DEV-83 is accepted, a second person must watch the Tech Lead sign in on
`members-dev.aiesecaustralia.org` and go through the checks in "Live results". They don't
sign in themselves, because only the Tech Lead's account may be on dev
(Tech Lead decision, 2027-01-01).
This also checks the registered callback, Firebase's forwarding of API
requests and cookies, and the deployed backend's configuration.

## Not built yet

- **The permission matrix as a database table** (spec §3.3): `/me` reads the in-code
  `BASELINE_PERMISSION_MATRIX` through `resolve_permissions` until then.
- **Frontend pages on real data**: features whose backend endpoints are not
  wired into `httpApi.ts` still read the mock API, even under real sign-in.
  See `docs/frontend.md` for which methods use the real backend.
- **Returning to any page after sign-in**: only the Admin console asks to come
  back (`auth/returnTo.ts`). A deep link into the main app (e.g.
  `/membership`) lands on Home after EXPA sign-in. Supporting it is the same
  `returnTo` call from the main sign-in page, with the path the guard came from.
- **Queueing unmatched sign-ins for an admin** (spec §9, optional).
