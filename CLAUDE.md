# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

---

## AIESEC Australia Tech Team

This file gives Claude persistent context on this project. Read it before making architectural, scoping, or process decisions — not just before writing code.

## Repo state & conventions

The project **skeleton** (DEV-0015) and the initial relational schema (#13) have
landed. The stack runs end-to-end, but no product features are built yet — see
"Current state" below.

### Stack & layout

Monorepo, two sub-projects:

| | Path | Stack |
|---|---|---|
| Backend | `backend/` | FastAPI · SQLAlchemy 2 + Alembic · Pydantic · **uv** (`uv.lock`) · Python **3.12** |
| Frontend | `frontend/` | Vite · React · TypeScript · **Material UI (MUI)** · **npm** (`package-lock.json`) · Node **22** (`.nvmrc`) |
| Database | — | PostgreSQL 16 — Docker Compose locally, Cloud SQL (Sydney) when deployed |
| Hosting | — | **Google Cloud (GCP)**, Sydney (`australia-southeast1`): Cloud Run (API), Cloud SQL (Postgres), Firebase Hosting (frontend + `/api` forwarding), Secret Manager, Artifact Registry |

**All deployment and hosting is on GCP** (decided 2026-11-09). **Auth is EXPA OAuth**:
people sign in with their EXPA account (AIESEC's own OAuth provider, `auth.aiesec.org`).
The backend runs the OAuth exchange and keeps its own short server-side sessions. The DB
is plain Postgres reached by connection string. Design and reasons:
`docs/design/gcp-deployment.md`.

> **Authentication:** EXPA sign-in is implemented in the backend (DEV-82) and
> frontend (DEV-83). The frontend uses relative `/api` URLs and the backend's
> HttpOnly session cookie. Mock sign-in is available for local development
> and tests only (`docs/auth.md`). Live sign-in works on the dev environment
> (2027-01-01, `docs/auth.md`, "Live results").
>
> Supabase and Vercel are being retired. Don't build new work on either.

### Running it

Local dev is the **full stack in Docker Compose** — the only prerequisite is
Docker. `Makefile` is the command entrypoint (`make` lists targets):

- `make bootstrap` — first run (build images, start, migrate, seed)
- `make up` / `make down` — daily start / stop
- `make test` — backend `pytest` + frontend `vitest`
- `make lint` — `pre-commit run --all-files` + `mypy`
- `make migrate` / `make migration name="…"` — Alembic (migrations are **not** auto-run)

`docs/local-development.md` covers running without Docker, environment variables,
and secret handling. `.env` is git-ignored; copy `.env.example` and fill it in.

Deployed environments (being set up; see the design doc for details):

| Environment | URL | EXPA | Gets new code |
|---|---|---|---|
| **dev** | `members-dev.aiesecaustralia.org` | EXPA production, with only the Tech Lead's own account (2026-12-31, `docs/auth.md`) | automatically, on every merge to `main` |
| **prod** | `members.aiesecaustralia.org` | EXPA production | only from an approved release tag (`vX.Y.Z`) that promotes the image already tested on dev |

Deploys run from GitHub Actions with Workload Identity Federation (no keys). Migrations run
as a Cloud Run Job before the new code goes live, so every migration must work with the
previous release too ("expand, then contract"). Never run `alembic downgrade` on prod.
Setup is commented `gcloud` scripts in `infra/`, not Terraform.

### Quality gates

- **Backend**: ruff (lint + format), mypy (strict), pytest — config in
  `backend/pyproject.toml`.
- **Frontend**: eslint, `tsc --noEmit`, vitest.
- **pre-commit** (`.pre-commit-config.yaml`): ruff + ruff-format on `backend/`,
  eslint on `frontend/`, plus file hygiene. Run `pre-commit install` once.
- **CI**: `.github/workflows/{backend,frontend}.yml`, path-filtered per sub-project;
  same checks as above. Every PR must be green before merge.

### Pre-push checklist (run these before opening or updating a PR)

CI will reject the PR if any of these fail — catch them locally first.

1. **`make lint`** — runs ruff + mypy on the backend and eslint + tsc on the
   frontend. Fix every error before pushing. Auto-generated files (e.g. Alembic
   migrations) are not exempt: ruff flags unused imports and old-style `Union`
   annotations in them too — clean them up manually.

2. **`make test`** — backend pytest + frontend vitest. A green lint with failing
   tests still blocks the PR.

3. **Alembic single head** — if you added a migration, run:
   ```
   make migrate   # or: docker compose run --rm backend uv run alembic heads
   ```
   There must be exactly **one** head. Two heads means your migration and one on
   `main` both forked from the same parent (this happens after merging `main` into
   your branch when both sides added a migration). Fix it with:
   ```
   docker compose run --rm backend uv run alembic merge heads -m "merge_<a>_and_<b>"
   ```
   Then clean the generated file (remove unused imports, use `X | Y` union syntax,
   import `Sequence` from `collections.abc`), commit it, and re-run `make lint`.

4. **No conflict markers** — after resolving a merge or rebase, grep for leftover
   markers before committing:
   ```
   grep -rn "<<<<<<\|=======\|>>>>>>>" backend/ frontend/
   ```
   Stage every resolved file (`git add`) so git stops treating them as unmerged.

### Current state

The backend serves `GET /` and `GET /api/v1/health`, and has the initial relational schema
(`lc`, `term`, `position`, `function`, `person`, `membership`, `team`, `team_member`),
the append-only `audit_log` with its `record_audit` helper, a repository layer and
baseline seeds — see `docs/data-model.md`. The frontend has its
first slice (theme, app shell, sign-in, Home, Profile, Membership summary) running on a
mock API, plus real-layout scaffolds for Tracking, Data and Settings (no KPI data yet) —
see `docs/frontend.md`. **Not built yet**: the real permission matrix and auth
resolution, the `attribute` / `kpi_record` tables, any backend feature API,
the Admin console, dashboards, reporting — see `docs/membership-tool-requirements-spec.md`
for what these entail.

The spec has moved ahead of the code. Positions, functions, the hierarchy rules and
the pages (spec §2, §2A, §3.4–3.6) are settled, but the existing schema and seeds
still reflect an older baseline: `docs/data-model.md` ("Known differences from the
spec") lists what to change. Still blocked on the spec's `TODO:`s: the KPI catalog
and the report templates.

The next tranche of backend work — schema alignment, the permission matrix, the
`attribute` / `kpi_record` tables, and real auth — is ticketed in
`.claude/ticket.md` (local and git-ignored; Jira is the shared source). It's a working
allocation list, not a permanent roadmap: update or clear it as tickets land.

**Deployment and EXPA sign-in** are ticketed in Jira (local working copy:
`.claude/tickets_sprint_6.md`). The target is a
**showcase in the second week of December 2026** on prod, then v1 about a month later.

**Showcase data (Tech Lead decision, 2026-11-30, replaces "demo data only"):** the
showcase aims to run on **real data**. At minimum it shows **real EXPA exchange numbers**:
aggregate counts per LC from EXPA's Analytics API, with no personal data (DEV-91). Real
member data (people, memberships) may go onto **prod only**, and only once the gate in
DEV-86 is met. Demo member data is the fallback. The Tech Lead has accepted the risk of
holding real member data before the security audit (DEV-68) and the privacy consult
(DEV-64) are done; DEV-86 lists what that covers. **Dev never holds real member data.**
A mock sign-in must never be enabled on a deployed environment. The EXPA developer guides
(`12. Dev guides/`) are AIESEC International's material and stay **out of git**.

### Frontend standards

- **UI:** Material UI (MUI). Style through the MUI theme only — no one-off CSS.
- **Accessibility:** WCAG AA. **Light theme by default**; dark mode is V2.
- **Brand:** logos in `frontend/images/`, colours in `docs/brand_guidelines.md` as
  optional accents. Text is always black or white (contrast table: spec §2A.11).
- **Pages and behaviour:** spec §2A is the source of truth. Until the backend
  endpoints exist, use mock data behind one API interface.

### Conventions

- **Branches**: `chore/DEV-XXXX_short_description` (`DEV-XXXX` = the Jira ticket).
- **Commits / PR titles**: prefixed with the ticket ID, e.g. `chore: DEV-0015 ...`.
- Changes land on `main` via PR; CI green is required.
- **Admin-facing changes update the admin guide in the same PR** (`docs/admin-guide/`,
  rules in its `README.md`, spec §10A). Plain language, screenshots from mock mode.

---

## Who this is for

AIESEC Australia's in-house volunteer dev team, building two internal tools over one term (Aug–Dec). Team is small (6 incl. Tech Lead), mostly 2nd-year uni students with limited experience, mentored by the Tech Lead as they build.

**The single most important constraint: annual turnover.** Leadership and dev team membership turn over roughly yearly. Every decision — architecture, tooling, docs, access control — should be made assuming the person who built it won't be here next year and the person maintaining it next year has zero prior context. When in doubt, favour:
- boring, common, well-documented tech over clever/novel solutions
- managed platforms over self-hosted infra
- data-driven config (tables, lookups) over hardcoded logic
- written documentation over tribal knowledge
- role-based access (GitHub Teams, position-based permissions) over access tied to named individuals
- no single point of failure in either code ownership or account access (e.g. ≥2 GitHub org owners, no admin powers held by only one person)

If a suggestion only works because one specific person understands it, that's a flag, not a feature.

---

## What we're building

### 1. Membership / Data Management Platform
Replaces scattered LC productivity spreadsheets with a single source-of-truth database, role-based access, analytics dashboards, and query-derived official reporting (NAMs, SONA, MTR). Full requirements spec: see `docs/membership-tool-requirements-spec.md` (or wherever this is placed in-repo).

**Core pillars:**
- **Auth:** OAuth login via **EXPA** (AIESEC accounts). Match EXPA's person id
  (`person.expa_id`), falling back to the AIESEC email on first sign-in.
- **Access control:** two-dimensional — **position × function**, not flat role checks (positions and functions are listed in spec §2, e.g. LCVP combined with oGV). Must be implemented as a data-driven permission matrix (DB table), not hardcoded if/else logic. Who may add or track whom follows the hierarchy rule (spec §3.4).
- **Data model:** single relational source of truth. No feature should require manually re-linking spreadsheets. KPI/productivity data granular enough that rollups and reports are computed via query, not maintained as separately-entered aggregates.
- **Analytics:** dashboards with custom date-range filtering (not fixed presets only).
- **Reporting:** NAMs, SONA, MTR generated from queries against granular data. Get and follow the actual current report templates before finalising schema — don't guess field lists.
- **Privacy/deletion:** genuine deletion requests must be honoured. Prefer **anonymisation over hard delete** where records have downstream aggregate/reporting dependencies (KPI history, generated reports). Map cascading effects explicitly. When the workflow is built, keep an audit trail of deletion requests (logging the action taken, not the deleted personal data itself). The in-app deletion-request workflow is a **later feature** (offered once in production, spec §8): do not build it this term. Collect only an AIESEC email as contact data (no phone, no personal email), and never build a feature that exports personal data.
- **Exchange SU linking:** out of scope to build this term, but the person/member data model should be designed so a future SU→application→opened-exchange table can FK into it later. Don't build the pipeline now.

### 2. Website (replacing WordPress)
Motivation for replacing WordPress (design/speed vs. CMS usability vs. need for dynamic features) should be clarified per-initiative, not assumed. If dynamic features are needed (EP applications, event registration, partner forms), treat it as a small web app and design it to **feed data into the membership platform** rather than existing as a disconnected silo.

---

## Explicit non-goals for this term (Phase 2 — flag, don't build)
- Exchange SU → opened exchange pipeline (design-ready only)
- Website ↔ membership tool shared auth/integration (unless the website project independently reaches that point)
- Automated/scheduled report generation or exports
- Mobile app / offline support
- Incoming exchange functions (e.g. iGV, iGTe)
- Dark mode and homepage customisation (V2)
- In-app deletion-request workflow (offered once in production)
- Any custom payment handling — if payments are ever needed, use Stripe or similar, never build it in-house

---

## Tech & infra defaults

| Area | Default |
|---|---|
| Budget | ~$500 AUD/year ceiling for hosting/infra, combined across both projects. Realistic target $100–350/year using free/managed tiers. The website's current WordPress hosting (Hostmate) is **not** counted. No Google for Nonprofits credits (not approved), so plan with none. The GCP billing account is shared by all software dev teams; budgets on it (`infra/70-budget.sh`): AU$500/year ceiling plus an AU$35/month early warning, alerts to `gcp-org-admins@`; **never** an automatic billing cap (it can shut down or delete prod). |
| Platform | **Google Cloud (GCP) for all deployment and hosting**, region `australia-southeast1` (Sydney). Projects `aiesec-au-mt-dev` and `aiesec-au-mt-prod` under the AIESEC Australia GCP organization (`aiesecaustralia.org`). |
| Database | **Cloud SQL Postgres 16**, Sydney: one smallest shared-core instance holding `membership_dev` and `membership_prod`, kept apart by separate DB users. Daily backups kept **7 days** + point-in-time recovery (the 7 days is also the privacy bound after anonymisation). No HA. Never a tier that auto-expires data. |
| File/image storage | **Cloud Storage** (Sydney, one bucket per environment, no public access), never stored directly in DB rows. Not created until the first upload feature needs it. |
| Hosting | **Cloud Run** (API, scale to zero) behind **Firebase Hosting** (frontend, custom domain, free SSL, forwards `/api/**` to Cloud Run). No load balancer: it would cost ~AU$330/yr. No self-hosted servers. |
| Auth | **EXPA OAuth** (`auth.aiesec.org`, for dev and prod). Managed by AIESEC International, so no passwords or custom identity system of ours. Developer apps are owned by the shared MC EXPA developer account, never a personal one. |
| Domain / DNS | Subdomains of `aiesecaustralia.org` (registered at Squarespace Domains, **expires 2027-10-23**, auto-renew on). **DNS stays on Cloudflare**, which the national team owns; records for Firebase must be "DNS only" (grey cloud). This is the one exception to "everything on GCP". |
| Infra as code | Commented, safe-to-re-run `gcloud` scripts in `infra/` plus checklists in the docs. Not Terraform. A console change gets copied back into the scripts in the same PR. |
| Access | Google Workspace groups on `aiesecaustralia.org` hold all GCP roles, never named individuals: `gcp-org-admins@` (the one admin group: org, billing, Owner on both projects, receives alerts) and `membership-tool-developers@` (edit dev, view prod; empty until devs have `aiesecaustralia.org` accounts). Groups can't hold people's `@aiesec.net` accounts, so **all GCP work (deploys, database, billing) is done as `hello@aiesecaustralia.org`, used only by the Tech Lead** (Tech Lead decision, 2026-12-04; accepted risks and recovery through the Workspace super admin in the doc below). Who owns what, the handover and offboarding checklists: `docs/access-and-ownership.md`. |
| Code hosting | GitHub Organisation account (not personal accounts) — apply for GitHub's nonprofit program for free Team-tier features. ≥2 org owners at all times. Access via GitHub Teams tied to role, not individuals. |
| Security | No outsourced security retainer. Instead: OWASP Top 10 as a dev checklist, Dependabot + Snyk free tier, one pre-launch external security/privacy audit, a one-page incident response plan. A genuine one-off Australian Privacy Act / APP compliance consult is worth paying for even though technical security is handled in-house. |
| IP/ownership | All code and infra accounts owned by AIESEC Australia as an entity, confirmed in writing — never under individual personal accounts. **Confirmed 2026-09-23** (resolves spec §12 #11): everything is owned by AIESEC Australia. |

---

## Working conventions

- **Documentation is not optional.** Every non-trivial design decision (schema choices, permission matrix logic, deletion/anonymisation approach) should be documented in-repo, written for a reader with zero prior context. This is direct mitigation for the turnover constraint, not busywork.
- **Scope discipline.** This term's job is a strong, realistic MVP — not the full long-term vision. When a feature request or design idea creeps toward "nice to have long-term," flag it explicitly as Phase 2 rather than quietly expanding scope or quietly dropping it.
- **Lookup tables over hardcoding** for anything likely to change across terms (functions, KPI types, permission rules) — a future non-technical admin or a future dev with no context should be able to reason about these from data, not code.
- **Mentoring context:** most contributors are 2nd-year students with limited experience. Code review and technical explanations should favour clarity and teaching over terseness — this is a training ground as much as a build.
- When giving technical specs, docs, or code, stay consistent with the stack/decisions above unless told they've changed.
