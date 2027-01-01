# MVP definition for the demo

**Status:** agreed, 2026-12-08. The build plan is at the end. **Owner:** Tech Lead (sole developer until the demo).
**Budget:** about 30 working hours. **Hosting:** Google Cloud (picked up again 2026-12-31): `docs/deployment.md`.

This doc says what each part of the app must do **for the demo**, what already exists,
what is left to build, and what is cut. The full product is in
`docs/membership-tool-requirements-spec.md` ("the spec"). This doc does not replace it.
Where the two disagree, this doc wins **until the demo** only.

Places marked **DECIDE** still need an answer before that part is built.

---

## 0. Decisions

| # | Question | Answer (2026-12-07) |
|---|---|---|
| D1 | KPI list per function, and its period | **Tech Lead fills in the metrics template** (`.claude/template_metrics.md`, kept locally; task 1.6 turns it into `backend/app/seeds/seed_metrics.py`, the shared source). **Done 2026-12-09:** the template was filled in and its questions answered; the catalog is seeded (task 1.6). |
| D2 | What "existing data" is | **An existing sheet**, exported to the CSV format in part 2. |
| D3 | Real or demo member data | **Demo data first.** Real data only if time is left, and only on the demo host, never in the repo or on a laptop's dev DB. The DEV-86 gate assumed Cloud SQL, so restate it for the chosen host before loading real people. EXPA exchange numbers are aggregates and are real from day one. **v1 (Tech Lead, 2026-12-24):** real memberships come from EXPA, checked live when someone is added (`docs/design/expa-member-sync.md`), under the same prod-only rules. |
| D4 | EXPA environment | **Production.** Client id and secret (sign-in) and a dev token (reading data) both go in `.env`. See part 3, "Credentials". |
| D5 | Which LC(s) | **Two views: an MC view and an LC view. The LC is Melbourne University (MU).** MU gets full demo data. The other Australian LCs get light data so the MC view has something to compare. |

### The two demo views

| | LC view (MU) | MC view |
|---|---|---|
| Who | MU LCP, LCVPs, TLs and members (demo personas) | MCP / MCVPs (demo personas) |
| Sees | MU only. Their function by default, the whole LC for the LCP | All LCs, with an LC selector and an Australia-wide total |
| Exchange numbers | MU's funnel (EXPA office id 1496) | MC Australia total (office id 1591), plus a per-LC breakdown |
| Membership | Add / move / extend within MU | Add to any LC, or to the MC |

The presenter signs in with EXPA as one real account. To show both views, give that
account's `person` row a membership in each view, or present from a laptop with the
local dev sign-in (step L), switching between seeded people. The dev sign-in can't run on
the demo host. **DECIDE:** which of the two you'll use on the day.

---

## 0A. What the existing tool does (AA2026 National Data Dashboard)

Read 2026-12-08 from `AA2026 National Data Dashboard.xlsx` (repo root, git-ignored, never
commit it) and its Apps Script. This is what the demo is compared against.

**Two kinds of numbers:**

| Kind | Examples | Grain | How it gets in today |
|---|---|---|---|
| **Productivity** (lead measures) | BnM: accounts engaged, stalls, lecture bashes. oGV: initial/final contact, CC booked/sat, IR calls. BD/ER: lead gen, lead con, meetings | Per LC, per **week** | Typed into LC sheets, pulled into the national sheet with `IMPORTRANGE` |
| **Performance** (lag measures) | oGV funnel: open, applied, accepted, approved, approval broken, realised, realisation broken, finished, completed. Process times. FnG: revenue, expenses, cash at bank. TM: MX funnel, HR size, retention, NPS/LPS. BD/ER: contracts, revenue | Per LC, per week or month | oGV funnel and process times: **Apps Script calling the EXPA Analytics API**. The rest: typed in by LCs |

**Everything is goal vs actual.** For each LC × metric × month there's a goal ("LC Goals" tab).
Each cell shows **G** (goal), **A** (actual), **GvA** = A ÷ G and **GAP** = A − G, by week, by month
and for the year to date.

**Productivity Score** for a function = the **average GvA** across that function's metrics
that have a non-zero goal (`AVERAGEIF(goal<>0, GvA)`). Shown with "−1", meaning how far
above or below 100% it is.

**Derived ratios:** conversions such as SU→OPEN %, OPEN→APP %, APP→ACC %, LeadGen→Meeting %
and APD per member. These are calculated, never typed in.

**The sheet's weeks are tied to the month, not ISO weeks.** A week never crosses a month
boundary (e.g. Jan W1 = 1–11, Feb W1 = 1–8, Apr has W5 = 27–30). The schedule is the "Data
Cleaning" tab and the script's `WEEK_SCHEDULE`. **We don't copy it** (Tech Lead,
2026-12-10): our weeks run Monday to Sunday (item 2 below), so weekly numbers won't line
up with the sheet's. The sheet's weeks also follow no fixed rule (27–30 April is its own
week, 28–31 December is merged), so they couldn't be calculated anyway.

**EXPA automation (Apps Script):**
- Weekly: one `performance_v3` call on office 1591 per week. It reads `doc_count` for
  `open_ogx`, `o_applied_7`, `o_an_accepted_7`, `o_approved_7`, `o_approval_broken_7`,
  `o_realized_7`, `o_realization_broken_7`, `o_finished_7`, `o_completed_7` for 9 LCs.
  GV only, because GTa and GTe aren't tracked.
- Monthly, for each LC: a `conversion_v2` call (`conversion_v2[office_id]`,
  `conversion_v2[status]=sign_up`, `programmes[]=7`, `conversion_v2[type]=person`). It reads
  `analytics.sign_up_to_applied_time`, `applied_to_matched_time` and
  `matched_to_approved_time`, which are process times in days.

**Other tabs:** "MC SONA Output" is the **SONA report layout**, which partly answers the
spec §7 TODO. "LC GFB" is LC finance by month. "TM Data" is still empty.

**Known flaws to avoid:** the year-to-date column **sums** every row, including Event NPS
and Cash at Bank, which should be an average and the latest value. Access tokens are
written straight into the script.

### What this changes in the demo

Decided by the Tech Lead on 2026-12-08: items 1–6 as written. For the metric list, shared
metrics are stored once, the labels are fixed and Home defaults are set (the metrics
template, see D1). **Changed 2026-12-09: Event NPS is in the demo** (averaged, never
summed).

1. **Goals and GvA are in the demo, at every level** (LC, function, team, member). Without
   them it looks weaker than the sheet. LC goals come from MC's goal sheets; VPs and TLs set
   function, team and member goals in the app. GvA, GAP and Productivity Score are
   calculated in queries. **Design: section 11.**
2. **Weeks run Monday to Sunday** (Tech Lead, 2026-12-10; this replaced a `reporting_week`
   table copying the sheet's calendar). Weeks are calculated (`app/core/weeks.py`), so
   there is no calendar to keep up to date. Tracking enters values per week, and the week
   view scrolls week by week. Months and years roll up from weeks: **a week that crosses a
   month is split by days** (Mon 28 Dec – Sun 3 Jan: 4/7 to December, 3/7 to January).
   Averages are weighted by those days; "latest" metrics use the latest week touching the
   month.
3. **Each metric stores how to combine values**: `sum` (counts), `average` (NPS, process
   time, ratings) or `latest` (cash at bank, HR size). This fixes the sheet's
   year-to-date bug.
4. **Metrics shared across functions** (e.g. `initial_contact` for all exchange functions):
   each metric is stored once, and a `function_metric` link table says which functions see it.
5. **EXPA numbers are synced, not fetched on every page view.** `make expa-sync` does what
   the Apps Script does: weekly funnel counts and monthly process times, for every LC, into
   one table of aggregate counts (no personal data). A year of weekly charts would
   otherwise need ~50 EXPA calls per page load. **This replaces DEV-91's "no copy in our
   database"**: the copy holds counts only. Run on demand for the demo; a schedule comes later.
6. **Productivity is tracked per member** (new) and rolls up to the LC per week (what the
   sheet has). That's the main thing the tool adds over the sheet.
7. **LC-level performance (FnG, TM, BD/ER, LCP): a few are in the demo** (Tech Lead,
   2026-12-08). They will likely come **from SONA**, run in this tool as a **governance**
   feature: each LC submits its monthly SONA, and its figures become the LC's performance
   numbers. **Design: section 9.** In short, a SONA number question linked to a metric
   writes that LC's monthly value when the form is submitted.
8. **Post-demo:** the rest of the LC-level performance metrics, the full SONA report
   output, importing the sheet's history, pulling goals straight from Google Sheets.

---

## 1. EXPA sign-in

**Goal:** sign in with EXPA, land on Home. No other sign-in in a deployed demo.

**Already built:** backend OAuth exchange, sessions, `expa_id` linking (DEV-82). Frontend
"Sign in with EXPA" and not-allocated page (DEV-83). Mock sign-in, and the local dev
sign-in against the real backend (step L), for local dev only.

**Left to do:**
- Live test against **EXPA production** (D4), end to end (login → Home → logout → session
  expiry). Check that the production app's registered redirect URI includes
  `http://localhost:8000/api/v1/auth/callback` for local testing, or test from the demo
  host once it exists. EXPA requires https redirect URIs (deck 01), which may rule out
  localhost.
- Make sure every person who will present has a `person` row with their AIESEC email
  and an active membership, or they'll hit not-allocated.
- Register the demo host's callback URL on the EXPA developer app once hosting is chosen.

**Out:** separate Admin console sign-in flow changes. It already reuses EXPA.

**Estimate:** 1.5 h

---

## 2. Data injection

**Goal:** the demo opens on a populated app: LCs, people, memberships, teams, and
several months of KPI records, so every chart has something to show.

**Already built:** lookup seeds (`seed_lookups.py`, the spec §2 lists, task 1.1), placeholder KPI
catalog (`seed_attributes.py`), `record_kpi` write path, Admin console screens to add
people and memberships one at a time.

**To build:**
1. **Seed alignment** (done, task 1.1): seven positions with level and rank, and the
   17 agreed functions.
2. **Demo catalog:** the KPIs from D1 as `attribute` rows, plus a `home_chart_default`
   per function.
3. **Demo seed script** (`make seed-demo`; built in task 1.7, which changed some of the
   details below: 8 LCs, `@demo.invalid` addresses, history from June 2026): every Australian LC and the MC,
   with state and EXPA office id. LC terms 26.1 / 26.2 / 27.1 and the MC term 2026/27. **MU in full** (LCP, an LCVP per main
   function, 2–3 teams per function, about 40 members). The other LCs light (5–10 members
   each, fewer metrics). An MC team (MCP, MCVPs). About 80–100 fictional people in total with `@aiesec.net`-style addresses that can't
   receive mail, memberships across positions and functions, and KPI records spread
   over the last ~6 months with a realistic trend. The presenters' own rows are added
   from an env var or a small local file, never committed.
4. **Import from the existing sheet (post-demo, see "Order and hours"):** a one-off script (`make import-sheet dir=…`) that
   reads the CSV files below and writes them through the existing repository functions
   (`admin_people`, `record_kpi`), so all validation and audit rules apply. CLI only, no
   upload UI. The demo seed itself is written in the same CSV format, so the importer is
   tested on fictional data before it ever sees real data.

**Out:** CSV import screen in the app (DEV-55), custom-field values (privacy brief Q9).

**Estimate:** in step 1 of the build plan. The importer is post-demo.

### Sheet format for import

Export each tab of the sheet as its own CSV, UTF-8, with these **exact header names**.
One folder holds all four files. Rows that fail validation are reported with their row
number, and **nothing** is written until the whole folder is clean.

Lookup values (LC, position, function) use the **keys** from spec §2 and the `lc` table,
not labels, so a renamed label never breaks an import. Dates are `YYYY-MM-DD`.

**`teams.csv`**: one row per team.

| Column | Required | Example | Notes |
|---|---|---|---|
| `lc` | yes | `MU` | LC name as in the `lc` table |
| `function` | yes | `ogv` | Function key |
| `term` | yes | `26.2` | Term name |
| `team_name` | yes | `oGV Team 1` | Unique within LC + function + term |

**`members.csv`**: one row per membership. A person with two functions has two rows.

| Column | Required | Example | Notes |
|---|---|---|---|
| `aiesec_email` | yes | `jane.doe@aiesec.net` | Joins rows for the same person. The only contact detail allowed |
| `full_name` | yes | `Jane Doe` | Must match on every row for the same email |
| `lc` | yes | `MU` | |
| `position` | yes | `team_leader` | Position key. Level must match the LC (spec §3.6) |
| `function` | for non-presidents | `ogv` | Blank for LCP / MCP (they get `president`) |
| `start_date` | yes | `2026-07-01` | |
| `end_date` | yes | `2026-12-31` | |
| `team_name` | no | `oGV Team 1` | Must exist in `teams.csv` for that LC + function |
| `leads_team` | no | `yes` | `yes` makes this membership the team's leader |
| `is_primary` | no | `yes` | At most one `yes` per person. Defaults to the highest position |

No phone numbers, personal emails, birthdays or free-text notes. The importer rejects
any column it doesn't know, so these can't slip in by accident.

**`kpis.csv`**: one row per person per metric per period.

| Column | Required | Example | Notes |
|---|---|---|---|
| `aiesec_email` | yes | `jane.doe@aiesec.net` | Must be in `members.csv` or already in the DB |
| `function` | yes | `ogv` | Picks which of the person's memberships it counts for |
| `metric` | yes | `info_sessions_run` | Metric key from the catalog (`seed_metrics.py`, task 1.6) |
| `period_start` | yes | `2026-11-01` | |
| `period_end` | yes | `2026-11-30` | Within the membership's dates |
| `value` | yes | `3` | A number. Blank cells in the sheet are skipped, not imported as 0 |

**Converting a wide sheet.** If the sheet has one column per metric (e.g. `Name | Week |
Info sessions | Calls`), that's fine: send one tab as-is and the conversion to the long
`kpis.csv` above is a small script step. Write the mapping (sheet column → metric key)
in the metrics template (D1) under "Questions".

---

## 3. EXPA exchange data

**Goal:** the Data page (and the MC/President Home) shows real outgoing exchange numbers per
LC for a chosen date range: applied, accepted, approved, realised for GV, GTa, GTe.
Aggregate counts only, nothing per person. Follows DEV-91.

**Reference:** everything learnt about EXPA's APIs (keys, quirks, live findings) is in
`docs/expa-api.md`.

**Already built:** `backend/scripts/expa_explore.py` (`make expa-explore`), a read-only
script that prints counts only. Run it first: it shows what EXPA actually returns before
anything is designed around it.

**What EXPA offers** (from the dev guides; to confirm with the script):

| Source | What it gives | Use in the demo |
|---|---|---|
| Analytics API (`analyze.json`, deck 03) | One call per date range and office: for each product (GV 7, GTa 8, GTe 9) and stage (applied, matched, accepted, approved, realised, finished, completed) the number of applications and of unique people, plus opens. The response has the requested office's totals **and one block per sub-office**, so a single call on MC Australia gives every LC. | **Yes**: the exchange funnel on Home and Data |
| GraphQL `committee(id)` | Office names, tags and sub-offices | **Yes**: LC ↔ office id mapping |
| GraphQL `memberPositions` | Member positions per office: function, role, term, dates | **Later**: a possible real source for memberships (D3), instead of the sheet. Personal data, so it follows the D3 rules. Findings and a proposal: `docs/design/expa-member-sync.md` |
| GraphQL `allOpportunityApplication` | Per-application records | **No**: per-person data, and Phase 2 (exchange pipeline) |

**Confirmed live, 2026-12-07** (`make expa-explore` with an MC-level dev token, EXPA production):

- The default analytics URL works: `GET https://analytics.api.aiesec.org/v2/applications/analyze.json`
  with `access_token`, `start_date`, `end_date`, `performance_v3[office_id]`. One call on
  `1591` returned all 24 Australian sub-offices.
- **The counts are wrapped**: `{"response": {...counts...}, "cached_at", "is_cached_response"}`.
  The 2024 guide shows them unwrapped. Read `response`.
- Each cell is `{"doc_count": applications, "applicants": {"value": unique people}}`.
  Opens are `open_o_programme_<product>.doc_count`. There are also `*_total` keys and
  `approval_broken_total` / `realization_broken_total`.
- In 2026-06-10 to 2026-12-07, Australia had 383 GV applications, 59 approved and 32
  realised. MU had 201 applications and 27 approved. GTa and GTe had applications only. The
  demo's exchange section will be mostly GV.
- `memberPositions` is readable: 4,689 positions on record for Australia, 569 for MU.
  That's a possible real source of memberships later (D3 rules apply).

**Office ids** (live): MC Australia `1591`, University of Melbourne `1496`. **Active LCs:**
MU `1496`, RMIT `1702`, UNSW `590`, USYD `656`. **Expansions:** Macquarie `1534`,
Monash `610`, UTS `2852`, UWA `671`, Murdoch `3909`. EXPA also has an office called
"MC Australia" (`2460`, typed LC) with no exchange numbers. The rest are marked
`[Closed]`. The demo seed creates the active LCs and expansions only.

**Credentials:** two kinds, both in `.env`, never committed or pasted into a chat or ticket.

| Variable | What | Used for |
|---|---|---|
| `EXPA_CLIENT_ID` / `EXPA_CLIENT_SECRET` | OAuth app credentials | Sign-in only (part 1) |
| `EXPA_ACCESS_TOKEN` | An EXPA dev token | Reading analytics and office data. It sees exactly what its owner sees |

- **Exploring locally:** the developer's own dev token is fine.
- **The deployed demo:** a token from the **shared MC EXPA account**, never a personal
  one. Otherwise the demo's data breaks when that person leaves or changes role. Find
  out whether dev tokens expire.
- **Post-demo option:** query EXPA with each user's own sign-in token instead of one
  shared token, so EXPA's permissions apply per person. That means storing live tokens
  server-side and refreshing them, so it's not for the demo.

**To build** (synced, not live: section 0A item 5):
- `lc.expa_office_id` (nullable, add-only migration), filled in for every LC by the seed.
- `make expa-sync`: for each Monday–Sunday week, one `performance_v3` call on office 1591,
  storing every LC's GV/GTa/GTe stage counts (applications and unique people), opens
  and broken counts. Monthly `conversion_v2` sign-ups (EOIs) and process times per LC
  and product. Stored in aggregate-only tables (built in step 4, `docs/exchange-data.md`). Re-running overwrites, never duplicates. A bad EXPA response
  stops with a clear message and leaves stored data untouched.
- `GET /api/v1/exchange/summary?start=&end=` reads the stored counts. MC sees every LC
  and the total, an LC user only their own LC (scope applied in the query).
- Tests with EXPA stubbed.
- A funnel table with GvA on the Data page, using the shared date range.
- `docs/exchange-data.md`: endpoint, parameters, how to make and rotate the token, how to
  run the sync.

**Risk** (largely retired): the URL, parameters and response shape were confirmed live on
2026-12-07, and the Apps Script uses the same call. `conversion_v2` was confirmed live on
2026-12-29, and a full default sync (283 calls) ran without errors (`docs/expa-api.md`).

**Estimate:** 3 h (step 4)

---

## 4. Home

**Goal:** after sign-in, everyone sees a summary for **their own function**, scoped to
what they're allowed to see.

**Built in step 7 (2026-12-30).** What Home shows and why: `docs/home-page.md`. It reads
the Data page's endpoints; the first `GET /api/v1/home/chart` was removed. The table and
rules below are the original plan, kept for history.

**Added after step 7 (Tech Lead, 2026-12-31):** the Metrics field takes several metrics,
up to 8 on one chart, on Home and the Data page. Same unit only; the Exchange and Partnerships funnels
stay apart. Rules: `docs/data-page.md`, "Comparing metrics". It wasn't in the MVP plan;
the Tech Lead asked for it.

**Demo layout** (same blocks for everyone; content follows function and scope):

| Block | Content |
|---|---|
| GvA tiles | This month's Productivity Score and GvA for the function's main metrics (MC/LCP: per function). Reuses the Data page query |
| Trend chart | The existing home chart: default KPI for the function, by month, with the KPI picker |
| Exchange snapshot | **Cut first if short.** For exchange functions, presidents and MC: this month's applied → approved → realised |

**Rules:** presidents (`president` function) see the whole LC; MC sees all LCs. This
answers home-chart.md question 4 for the demo. A viewer with no data sees "–" (as on the
Data page), not 0.

**To build:** wire the chart and the tiles in `HomePage.tsx`. The tiles call the Data
page's GvA endpoint for the current month, so there's no new endpoint.

**Estimate:** 1 h (step 7). History: there has been no hour budget since 2026-12-22.

---

## 5. Membership management

**Goal:** the Membership summary works end to end against the real backend: list,
search, add (including transfer by existing email), extend term, move to team.

**Already built:** backend endpoints for all of these (`members.py`, DEV-43/47). Admin
console People and Memberships screens.

**Known gaps:** none left from step 2 (done 2026-12-24). All reference data comes from
the backend; see step 2 in the build plan below.

**To build:**
- Serve positions/functions/teams from the backend and drop the mock fallback for
  everything this page uses.
- Click through every action as LCP, LCVP, TL and MC on the seeded data, fix what breaks.
- First/last name split (spec §2A.5) is **cut** for the demo: keep `full_name`.

**Out:** permissions table on this page (spec §2A.5, last bullet).

**Estimate:** 1.5 h (step 2)

---

## 6. Tracking

**Goal:** a member or leader can enter KPI values for a period and see their history,
for their own function. A leader can do the same for people below them.

**Already built:** `kpi_record` table and `record_kpi` (validation, team resolution).
`TrackingPage.tsx` has the "My tracking" / "Track someone" layout with empty tables.

**Demo behaviour:**
- **Period:** productivity metrics are weekly. The form picks a **Monday–Sunday week**
  (section 0A item 2) and scrolls to other weeks, not free dates. A record's
  `period_start`/`period_end` are that week's Monday and Sunday. "Per event" metrics are
  entered as a count for the week.
- **My tracking:** function switcher (if more than one function) → one row per KPI for
  the chosen period → enter or edit values → save. Below it, a history table (period,
  KPI, value, recorded by).
- **Track someone:** pick a person in scope and below your rank (rule already in
  `permissions.py`) → the same form, saved with `source = leader`.
- **Team grid (stretch):** a leader enters one KPI for every team member for a period in
  one table. Build only if time is left.
- Edits update the existing row for that member + KPI + period (no duplicates) and are
  audit-logged.

**To build:**
- `GET /api/v1/tracking/{membership_id}?start=&end=` and
  `PUT /api/v1/tracking/{membership_id}` (bulk upsert for one period), with the
  permission + rank checks.
- Frontend form + history table on `TrackingPage.tsx`.

**Out:** CSV import UI (DEV-55), reminders, per-function self-reporting rules (allow
self-reporting for all functions in the demo), team grid.

**Estimate:** 4 h (step 3)

---

## 7. Data (analytics)

**Goal:** answer "how is my LC / function / team doing over this date range?" with
tables and a chart, plus an Australia-wide view for MC.

**Built (step 5, 2026-12-29):** everything below except the report generator. The rules
(proration, fall-through, who sees what) are in `docs/data-page.md`.

**Demo behaviour** (modelled on the sheet's Productivity and Performance dashboards):
- Custom date range (already in the UI) applies to everything. Presets: this month, this
  term, year to date.
- **GvA table:** one row per metric, grouped by function, with **G / A / GvA / GAP** for
  the range, plus each function's **Productivity Score**. Actuals combine by the metric's
  aggregation (`sum` / `average` / `latest`). Goals for the range are the sum of the
  monthly goals it covers, prorated by days for part months.
- **Breakdown:** the same table one level down (MC → by LC, LC → by function, function →
  by team, team → by member), plus member headcount.
- **Performance section:** the oGV funnel from the EXPA sync with GvA, the oGV
  conversion % (OPEN→APP, APP→ACC, ACC→APD, APD→RE), and the SONA-linked LC metrics.
- **Chart:** one simple chart, a selected metric's weekly actuals against the goal line.
- **Australia-wide:** MC only, the same query with the LC filter removed.
- Person-level rows can be shown but never exported.

**Endpoints** (all `GET`, the view as query parameters: `start`, `end`, and optionally
`level` with `lcId`, `functionId`, `teamId` or `membershipId`; no level = the viewer's
default view):
- `/api/v1/analytics/gva`: productivity tables, performance, conversion rates.
- `/api/v1/analytics/breakdown?metric=`: one metric one level down, with headcount.
- `/api/v1/analytics/series?metric=`: one metric by week (by month for monthly EXPA
  numbers), against its goal.

**Out (post-demo):** the report generator (graph builder) and NAMs / MTR. The
"Report generator" button stays as the existing "not built yet" dialog.

**Estimate:** 4.5 h (step 5)

---

## 8. Settings

**Goal:** nothing broken. Settings is a placeholder in the spec, apart from MC managing
functions.

**To build:** check that the MC Functions screen saves through the backend
(`positions_functions.py`), not the mock. Everything else stays a placeholder.

**Estimate:** 0.5 h

---

## 9. SONA (governance)

> **Moved out of the MVP (Tech Lead, 2026-12-30):** SONA is deferred to a later stage,
> possibly v2. The design below is kept for when it is picked up. Until then the
> LC-level numbers it would have supplied (revenue, HR size, contracts, MoUs) have no
> way in; see step 6.

**What SONA is** (Tech Lead, 2026-12-08): a **monthly form** each LC's leaders fill in.

- **Questions are written by the MC.** OD collates them. Each MCVP writes the questions
  for the LC department heads in their function.
- **Three sets of questions:**
  - **Network** questions, answered by every LCVP.
  - **Function** questions, answered by the LCVP of that function (oGV questions for the
    oGV VP, and so on).
  - **LCP** questions, answered by the LCP. LCPs answer **only** these.
- **Answer types:** short answer, paragraph, number. Mostly qualitative.
- **The form shows that month's data** next to the questions: the VP's function numbers
  with GvA, and EXPA numbers for exchange functions. People answer looking at the facts.
- **The MC reads the compiled output**, one block per function per month across all LCs
  (the sheet's "MC SONA Output" tab).

**How it fits the data model** (proposal):

| Table | Holds |
|---|---|
| `sona_question` | Month, set (`network` / `function` / `lcp`), function (for function questions), answer type (`short` / `paragraph` / `number`), prompt, order, optional linked metric, active |
| `sona_submission` | LC, month, respondent's membership, status (`draft` / `submitted`), submitted at |
| `sona_answer` | Submission, question, `value_text` or `value_number` |

- **LC-level performance comes from number questions linked to a metric.** A number
  question such as "Total revenue this month" or "HR size" links to a metric. When the
  SONA is submitted, the number becomes that LC's value for the month. It then shows on
  the Data page with GvA, like every other metric. This answers section 0A item 7: no
  separate entry screen, and the values are monthly, per LC, and not tied to a member.
- **Who answers what** follows the respondent's active membership: an LCVP gets network
  questions plus their function's, and an LCP gets LCP questions only. A person with two
  VP functions gets both function sets.
- **Who sees answers:** the respondent and their LCP see their own LC. MC sees all LCs.
  Other LCs never see each other's answers (`lc` vs `all` scope, as everywhere else).
- **Audit-logged** when a submission is created or submitted.
- **Free text is personal data** if someone writes about a person. The form tells people
  not to name members. A deletion request covers SONA answers too.

**Demo slice (if the budget allows, see below):** questions loaded by seed (no
question-writing screen yet), the monthly form with that month's data beside it, submit, a
read-only MC compiled view, and 2–3 number questions linked to metrics (e.g. total
revenue, HR size, new contracts).

**Post-demo:** a question-writing screen for OD and MCVPs, deadlines and reminders,
copying last month's questions, PDF/print output.

**Decided (Tech Lead, 2026-12-08):**
- **Core questions every month, plus variable questions for specific months.** In
  `sona_question`, `month` is empty for a core question (asked every month) and set for a
  variable one (asked that month only). Retiring a core question sets `active = false`,
  so past answers keep their question.
- **One submission per person per month.** Two oGV VPs in one LC give two submissions.
  - Consequence for linked number questions: if two people answer the same LC metric for
    the same month (e.g. two FnG VPs both give revenue), the **most recently submitted**
    answer is the LC's value. The MC view shows both answers, so a mismatch is visible.
- **SONA is in the demo.** The time comes from trimming other steps (see "Order and hours").

**Still to decide:** can a submission be edited after it's submitted, and until when?
Default for the demo: editable until the end of the following month, then locked.

---

## 10. Replacing the existing tool

The national dashboard (section 0A) is to be **replaced** by this tool, not run alongside
it. The demo shows the replacement working. Full replacement (v1) needs everything the
sheet does today:

| The sheet does | This tool | When |
|---|---|---|
| Weekly productivity per LC × function | Tracking per member, rolled up per LC per week (Mon–Sun) | Demo |
| Goals per LC × metric × month ("LC Goals") | `kpi_goal`: LC goals imported from MC's goal sheet (`make import-goals`); function, team and member goals set in the app (section 11) | Demo. **Direct Google Sheets sync: v1** |
| G / A / GvA / GAP, Productivity Score | Calculated in queries | Demo |
| oGV funnel from EXPA (weekly) + process times (monthly) | `make expa-sync` | Demo (on demand). **Scheduled sync: v1** |
| Conversion % (SU→OPEN, LeadGen→Meeting…), APD per member | Calculated in queries. Per member uses real headcount from memberships | Demo for oGV. **Rest: v1** |
| FnG, TM, BD/ER, LCP performance | SONA number questions linked to metrics | 2–3 in demo. **Rest: v1** |
| MC SONA Output | SONA compiled view | Demo (read-only). **Question writing: v1** |
| GV sign-ups ("SU Data", BnM # GV SU) | EXPA `conversion_v2` sign-ups, monthly, one number for all products (`docs/expa-api.md`) | Demo (step 4). Weekly sign-ups: v1 |
| TM data | Not defined in the sheet either | Later |
| Who is in each LC, in which position and function (kept by hand in LC sheets) | **EXPA member sync** (`docs/design/expa-member-sync.md`): Add member picks the person from the LC's EXPA list and checks their position live; sign-in refreshes it; the tool only adds extra functions. Before it: people are matched by EXPA id only and `aiesec_email` becomes optional (its own ticket). LCs must have their people on EXPA | **v1** |

---

## 11. Goals and terms

Decided by the Tech Lead, 2026-12-09.

**Terms (reporting periods).** Two a year: **`.1` runs 1 Dec – 31 May, `.2` runs 1 Jun –
30 Nov**, named after the year they mostly fall in (Dec 2025 – May 2026 = **26.1**, Jun –
Nov 2026 = **26.2**, Dec 2026 – May 2027 = **27.1**). They change only by a motion at
legislation, so they're **data** in the `term` table, never code. **MC terms are different:
1 August – 31 July** (Tech Lead, 2026-12-10), also rows in `term`. A Monday–Sunday week
can cross a term or month boundary; a record belongs to the membership it was entered
against, and monthly figures split the week by days (section 0A item 2).

**Where goals come from.**
- **LAG (performance) goals, and some LEAD goals, are set by MC** in Google Sheets (the
  "LC Goals" layout: one goal per LC × metric × month). They're LC-level targets, **not
  personal data**, so the demo uses the real ones. `make import-goals` reads a CSV export
  (git-ignored) and maps each sheet metric name to a metric key. Names it doesn't know are
  reported, never guessed. The sheet's "PR" block is **ER**.
- **LEAD (productivity) goals are set inside the LC**: a VP for their function, a TL or VP
  for a team or a member. They do this in the app.

**Levels.** A goal always belongs to an LC, and can narrow to a function, a team or one
member. Stored **per month** at every level; a weekly goal ("10 a week") is converted when
it's entered: × (days in the month ÷ 7), and only for `sum` metrics.

**A member goal must fall inside the membership** (Tech Lead, 2026-12-10): its month must
overlap the membership's dates (a membership ending 15 November can have a November goal,
not a December one). A team or member goal also needs a metric their function uses, the
same as a function goal. `set_goal` refuses both.

**Which goal a view compares against:**
1. A goal **set at that level** wins. A VP's overarching 500 is what the function view
   shows, even if the member goals add up to more.
2. Otherwise, the **sum of the goals one level down**: 10 members × 100 lead gens = a
   function goal of 1,000.
3. Nothing at any level: actuals only, no goal.

So a member sees their own goal, a TL their team's, a VP the function's, and the LC or MC
view the LC's. Each view is consistent within itself, even where levels disagree on
purpose.

**Who may set goals:** the same rule as recording for someone (spec §3.4): a person can
set goals for people and teams below their rank in their scope. A VP sets their function's
goal; MC's LC goals arrive through the import. Members don't set their own goals.

**Also seen in the "LC Goals" tab, for task 1.6:** goals exist for EXPA numbers (oGV opens
→ completes, process times), so those stages need metric rows that goals can point at.
Some goals are calculated (% EOI→Open, APD per member, P/L, retention): post-demo, except
the oGV conversion rates. Metrics with MC goals but missing from the template (e.g. BnM
GV sign-ups, now called **EOIs**, events, social media posts, Instagram followers; BD new
contracts, revenue, NPS) are added in 1.6 where they have goals.

**Owned numbers (Tech Lead, 2026-12-09).** When two portfolios have a goal for the same
number (oGV "# OPENs" and BnM "# GV Opens"), one role owns it and the other only
references it. Marketing (any naming variant) owns EOIs; exchange (oGX, or the product
function) owns OPENs onward. Only the owner's goals count: the import (1.8) loads the
owner's row, and only an owner function may set a function goal (3.4). Stored as
`function_metric.owner` (`docs/data-model.md`).

**Goals for `average` and `latest` metrics (for 3.4 and 5.1).** For Event NPS, partner
NPS, Instagram followers and HR size, "the sum one level down" and "× the reporting
weeks in the month" don't apply. 5.1 combines lower-level goals with the metric's own
aggregation (an average of NPS goals, not a sum), and 3.4 converts a weekly goal to a
monthly one only for `sum` metrics.

---

## Cut for the demo, flagged as post-demo

These are in the spec's MVP but not in this demo. They are cut, not dropped:

- `permission_matrix` as a DB table and its editing screen. The baseline stays in code
  (`app/core/permissions.py`) for the demo.
- Report generator, NAMs / MTR, and SONA (section 9; moved out 2026-12-30).
- CSV import UI, sheet importer, team grid entry.
- Editing which functions see a metric, and a metric's aggregation, in the Admin console
  (seeded only). MC entering LC goals in the app (they come from the goal sheet import).
- First/last name split, removal of `personal_email` / `phone` columns.
- Level-match DB trigger (spec §3.6). The application check stays.
- Deployment and hosting.

---

## Order and hours

Build in this order. Each step leaves the app demoable. Revised 2026-12-08 after reading
the existing dashboard (section 0A) and adding SONA (section 9). The Tech Lead chose to
trim other steps to fit SONA. Step L was added when planning: without it nothing can be
tested locally against the real backend.

The demo was skipped (Tech Lead, 2026-12-22): there is no hour budget from here; the
table is kept as a record.

| Step | Part | Hours | Running total |
|---|---|---|---|
| 0 | EXPA explored, metric list filled in, existing tool read | 1 (done) | 1 |
| L | Local dev sign-in as a seeded person (build plan L) | 1 (done) | 2 |
| 1 | Schema: `function_metric`, metric aggregation, weeks (Mon–Sun, calculated), `kpi_goal` with levels, `lc.expa_office_id`, term levels. Seed alignment, real metric catalog, MU/MC demo seed, **goal import** | 8.25 | 10.25 |
| 2 | Membership fixes: only what the demo clicks (part 5) | 1.5 | 11.75 |
| 3 | Tracking per week (Mon–Sun), no team grid (part 6), **plus setting goals for function, team and member (section 11)** | 6 | 17.75 |
| 4 | `make expa-sync` + exchange funnel (part 3) | 3 | 20.75 |
| 5 | Data page: GvA tables like the sheet (productivity + oGV performance), **goal levels**, date range, MC/LC. Simple chart, no builder (part 7) | 5 | 25.75 |
| 6 | SONA: question/submission/answer tables, seeded questions, monthly form with that month's data, submit, MC compiled view, 2–3 linked number questions (section 9) | 6 | 31.75 |
| 7 | Home: GvA tiles + the existing chart (part 4) | 1 | 32.75 |
| 8 | EXPA sign-in live test + Settings check (parts 1, 8) | 1 | 33.75 |
| 9 | Full click-through rehearsal, fixes | 1.5 | 35.25 |

Steps 0 (exploring, 1 h) and L (dev sign-in, 1 h) are done, 2026-12-09. The sheet
importer (real productivity history) moves to post-demo, so the demo's real data is the
EXPA numbers and MC's goals.

**Goals at every level were added on 2026-12-09 (+3.75 h), and the metric catalog grew
(+0.5 h, metric descriptions and owners). The plan is now 4.75 h over the 30 h budget.** Term levels in 1.7 (2026-12-22) added 0.5 h: 5.25 h over. **Decided (Tech Lead, 2026-12-09): keep everything for now.** If time
runs short, cut in this order:

| Cut | Saves | What the demo loses |
|---|---|---|
| Home exchange snapshot | (inside step 7) | A small extra on Home |
| Merge 3.3 "Track someone" into 3.4 "Set goals" (one person picker, one page) | 0.5 h | Nothing visible |
| Home GvA tiles (keep the chart) | 0.5 h | The at-a-glance numbers on Home |
| Data page chart (keep the tables) | 1 h | A trend line; the tables show the same numbers |
| SONA MC compiled view (show one LC's submission instead) | 1 h | The MC-wide SONA read-out |
| SONA trimmed to the form only (no linked numbers) | 1.5 h | SONA feeding LC-level numbers into GvA |

Each step is one branch and PR (`feat/DEV-XX_...`), with `make lint` and `make test`
green before merging.

---

## Build plan

Small tasks, in order. Each one is **0.25–1.5 h**, ends with something you can check, and
can be committed alone. Hours add up to the step totals in "Order and hours".

### How to work each task

1. Branch per **step** (`feat/DEV-XX_<step-name>`), a commit per **task**
   (`feat: DEV-XX <task id> <what>`).
2. Backend first, with a test, then the UI.
3. Before each commit: `make lint` and `make test`. If you added a migration, check there's
   exactly one Alembic head (CLAUDE.md, pre-push checklist).
4. A schema change updates `docs/data-model.md` in the same commit. An Admin console change
   updates `docs/admin-guide/`.
5. Tick the task here (`[x]`) when it's merged.

**Ground rules for every task:** scope filters go in SQL, never in the UI. Every write goes
through a repository function and is audit-logged. No personal data in audit diffs, logs or
the EXPA sync table. Nothing real in the seed.

---

### Step L: local dev sign-in (1 h)

Without this, the real backend can only be reached through EXPA sign-in, which may not
work on localhost and gives you one account. You need to switch between MU LCP, an oGV
TL and an MCVP to test anything.

**Done 2026-12-09.** How to use it: `docs/auth.md`, "Local dev sign-in".

- [x] **L.1 Backend dev login** (0.5 h)
  - `POST /api/v1/auth/dev-login {email}` creates a normal server-side session for an
    existing, active, allocated person, using the EXPA callback's rules (it skips only the
    email-domain check). Audit-logged as `auth.dev_login`. `GET /api/v1/auth/dev-personas`
    lists who you can pick.
  - Enabled only when `DEV_LOGIN_ENABLED=true`, otherwise both endpoints answer 404. **The app
    refuses to start** if it's enabled and `APP_BASE_URL` or `FRONTEND_ORIGIN` isn't
    localhost, checked on the parsed host name (CLAUDE.md: a mock sign-in must never be
    enabled on a deployed environment). Off in `.env.example`.
  - A person with no `expa_id` gets the placeholder `dev-<person id>`, because every request
    finds its person by `expa_id`. A real EXPA sign-in then no longer matches them by email
    until "Unlink EXPA". Fine for seeded people. Keep it in mind if a presenter's row is
    used with dev login before their first EXPA sign-in.
  - Files: `backend/app/api/v1/dev_auth.py`, `backend/app/schemas/dev_auth.py`,
    `backend/app/config.py`, `backend/app/main.py`.
- [x] **L.2 Frontend dev mode** (0.5 h)
  - `VITE_AUTH_MODE=dev`: the real HTTP API, with the main and Admin console sign-in pages
    listing the people to pick from. A production build ignores `dev`, as it does `mock`.
  - Files: `frontend/src/api/{authMode,devSession,index}.ts`,
    `frontend/src/auth/DevPersonaList.tsx`, `frontend/src/pages/SignInPage.tsx`,
    `frontend/src/admin/AdminSignInPage.tsx`.
  - Left over (minor): the Admin console sign-in footer in dev mode still shows the mock
    mode's wording.

---

### Step 1: foundation (7.75 h)

- [x] **1.1 Seed alignment** (1 h). **Done 2026-12-09** (now part of migration `0001_initial_schema` after the
  squash; details in `docs/data-model.md`, "Seed data").
  - The seven spec §2 positions with level and rank. **17 functions** (Tech Lead,
    2026-12-09): spec §2's fifteen with **MX replacing TM**, plus **MKT** and **EwA**,
    names some LCs use. Spec §2 updated to match.
  - The six old placeholder functions (`igv`, `igte`, `ogta_oget`, `fnl`, `pmim_digital`,
    `mxp`) were **deleted**, a one-off since no database held data. `mkt` was kept.
  - **For 1.6:** BnM, Events, PM, MaC, DM and MKT are naming variants of marketing work.
    Link each marketing metric to every variant that uses it. Grouping variants together
    on the Data page (a "marketing family") is post-demo.
- [x] **1.2 Metric schema** (1 h). **Done 2026-12-09** (migration `0002`; details in
  `docs/data-model.md`, "`function_metric`" and "`attribute.aggregation`"). `sum_by_function` was renamed
  `rollup_by_function`. **Open for 6.3:** a membership with no function (LCP) can only
  record KPIs shared by every function. **Post-demo:** an Admin console option to pick
  a metric's aggregation and its functions.
  - Migration: `function_metric (function_id, attribute_id)` with a unique pair, and
    `attribute.aggregation` (`sum` / `average` / `latest`, default `sum`, CHECK constraint).
  - Repository: `metrics_for_function(function_id)`. `check_kpi_for_function` (home chart
    default, `record_kpi`) accepts a metric linked to the function. `attribute.function_id`
    stays for old rows.
  - Rollups respect `aggregation`: `sum_by_function` and the home chart use it.
  - Done when: tests show one metric visible to two functions, an `average` metric not
    summed, and `record_kpi` refusing a metric not linked to the membership's function.
- [x] **1.3 Weeks** (0.5 h). **Done 2026-12-09, revised 2026-12-10**: weeks run Monday to
  Sunday and are calculated in `app/core/weeks.py` (`week_of`, `weeks_between`, `Week.label`,
  `next`/`previous`), with no table. The first version was a `reporting_week` table copying
  the sheet's month-bound calendar; it was never committed. Details: `docs/data-model.md`,
  "Weeks".
- [x] **1.4 `kpi_goal` with levels** (0.75 h). **Done 2026-12-09** (migration `0003`;
  `docs/data-model.md`, "`kpi_goal`"). `set_goal` accepts inactive metrics (EXPA, SONA).
  - Table `kpi_goal (lc_id, function_id?, team_id?, membership_id?, attribute_id, month
    (first day of month), value)`: one goal per level × metric × month (section 11).
    Repository: `set_goal`, `goals_for`.
  - Done when: tested, and documented in `docs/data-model.md`.
- [x] **1.5 `lc.expa_office_id` and `lc.short_code`** (0.25 h). **Done 2026-12-09**
  (migration `0003`).
  - Nullable, unique. `short_code` is the sheet's names (USYD, UNSW, UTS, MQ, MU, MON,
    RMIT, UWA, MUR), used in tables and the CSV format.
- [x] **1.6 Real metric catalog** (1.25 h, was 0.75). **Done 2026-12-09** (migration
  `0004` for `attribute.description` and `function_metric.owner`; details in
  `docs/data-model.md`, "Seed data" and "`function_metric`").
  - Added from the goal sheet: EOIs, oGV OPENs through completes and process times
    (inactive, owned), events run, Instagram followers, BD/ER contracts, MoUs, revenue
    and partner/delegate NPS. Left post-demo: the derived rows (% rates, per-member
    ratios, P/L), the MX funnel and other TM rows, FnG rows other than total revenue.
  - Answers (Tech Lead, 2026-12-09): `ec_booked`/`ec_sat` are exchange chats (the
    sheet's "CC"); `posts_created` is the lead measure for making posts, for the six
    marketing variants only; BD and ER never share metrics.
  - `backend/app/seeds/seed_metrics.py`: the metrics from the metrics template (D1) as
    Python data, each linked to its functions, plus Home defaults. Deactivate the
    placeholder KPIs from `seed_attributes.py`. Event NPS: seeded, `average`, **active**.
  - LC-level performance metrics for SONA (section 9), seeded inactive in Tracking because
    they come from SONA: `total_revenue` (sum), `hr_size` (latest), `new_contracts` (sum).
  - Done when: `make seed` loads the catalog, and the oGV function shows 5 metrics.
- [x] **1.7 Demo seed** (2.5 h, done 2026-12-22; +0.5 h for term levels)
  - `make seed-demo` (`backend/app/seeds/seed_demo.py`, shape in `demo_plan.py`).
    Everything goes through repository functions; only the first MCP is inserted
    directly (audited as `seed.bootstrap`). Details: `docs/data-model.md`, "The demo seed".
  - **No `--reset`.** The audit log is append-only and people are never hard-deleted, so
    "delete demo rows" would fight the design. It refuses if any `@demo.invalid` person
    exists; to start over locally: `docker compose down -v && make bootstrap && make seed-demo`.
  - **Term levels:** `term.level` (`lc` / `mc`, NULL = any). MC terms overlap LC terms, and
    a September LC member used to land in the MC term (a real bug in Add member, fixed).
  - LCs USYD, UNSW, UTS, MQ, MU, MON, RMIT, UWA and the MC, with state, office id and short
    code. Murdoch is not seeded (Tech Lead, 2026-12-10). LC terms 26.1, 26.2, 27.1, 27.2;
    MC term 2026/27 (1 Aug 2026 – 31 Jul 2027).
  - **MU:** LCP, LCVPs for oGV, oGTa, BnM, BD, ER, FnG, MX; 7 teams (oGV 3, oGTa 2,
    BnM 2); about 43 people. **Other LCs:** 6–9 each. **MC:** MCP; MCVPs for BD, BnM, oGX,
    OD, and one MCVP with the double role MX & FnG; MCDs as regional directors (NSW, VIC,
    WA RD, no function). *Open (post-demo):* should an RD only see their state's LCs?
  - Weekly records from the week of 1 June 2026 (term 26.2) to last week, with a rise
    through each term, dips in exam weeks and the December holidays, and ~15% of weeks
    missing. Member, team and function goals for MU, 10–20% above the typical actual.
    LC goals come from 1.8.
  - Presenters: `backend/app/seeds/presenters.local.csv` (git-ignored), columns
    `email,full_name,lc_short_code,position_key,function_key`. One person can't hold an
    LC and an MC membership at once (spec §3.6), so "MU LCP + an MC position" needs two
    people.
  - Result on a fresh DB: 104 people, 195 memberships, 6,289 records, 2,268 goals, 8.3 s.
- [x] **1.8 `make import-goals`** (1 h, done 2026-12-22: the real export loaded 1,774 LC
  goals, 79 of them MU oGV goals)
  - Reads a CSV export of MC's goal sheet ("LC Goals" layout: portfolio, metric, then one
    column per LC × month). A **committed** mapping from sheet metric names to metric keys
    (`backend/app/seeds/goal_sheet_names.csv`; labels only, no goal values; PR → ER). The
    export itself is git-ignored. Upserts LC-level goals with `set_goal`. Prints what it
    loaded and every name it couldn't map. Never guesses.
  - Decided 2026-12-22: a 0 in the sheet means no goal (the sheet is pre-filled with
    zeros); the sheet is the source of truth for that year's LC goals, so re-importing
    removes LC goals whose cell is now empty; only the owning portfolio's row is loaded.
  - Done when: tested on a small hand-made CSV, and the real export loads MU's oGV goals.

---

### Step 2: membership (1.5 h)

- [x] **2.1 Reference data from the backend** (1 h; done 2026-12-24)
  - Positions, functions, LCs and teams come from the backend in `httpApi.ts`. Remove the
    mock fallback for every method the Membership page uses (the "KNOWN GAP" comment).
    Add a small `GET /api/v1/reference` if `membership-options` doesn't cover it.
  - Done when: no Membership page call reaches the mock in dev mode.
  - Done: `membership-options` also sends positions (in use, by rank) and functions, in
    the frontend's shape; `getReferenceData` has no mock fallback.
  - **Presidents have no function** (Tech Lead, 2026-12-24), as in the data model and the
    seeded data: `function_for_position` (`app/core/permissions.py`) stores null for an
    LCP or MCP on Add member, Assign and Correct, and refuses `president` for anyone
    else. Add member and the Admin dialogs show no Function field for them, and Edit
    details never offers President.
- [x] **2.2 Click-through** (0.5 h; done 2026-12-24 over the API, browser pass by the Tech Lead)
  - As MU LCP, an MU TL and an MCVP: list, search, add (new email), add (existing email,
    which transfers), extend term, move to team. Fix what breaks. Each fix is its own small
    commit.
  - Found and fixed: nothing set `team.leader_membership_id`. Now adding a Team Leader to
    a team with no leader makes them its leader (audited `team.set_leader`; Tech Lead,
    2026-12-24). A demo seeded before this has no leaders until it is reseeded.
  - Found, **flagged for v1**: the backend's "today" is UTC. Between midnight and about
    11am Australian time, a member added "from today" isn't current yet (missing from the
    Members list; a transfer is refused as "coming up elsewhere"). Spec §4.1 ties
    timezone to the LC's state, so this needs its own small plan.
  - Browser pass (Tech Lead, 2026-12-24), changed in Add member:
    - **Names up front.** First and last name are part of the form from the start, not
      asked after pressing Add. There's no live email check, because it would let adders
      probe emails.
    - **Full-year terms.** The Term list offers "YY (full year)" (YY.1's start to YY.2's
      end, filed under YY.1), preselected for LCVP and LCP (`frontend/src/lib/terms.ts`).
    - The "Fixed to your LC." hint is gone.
  - Raised in the browser pass, **for v1**: take LC structure from EXPA instead of adding
    everyone by hand. Decided in `docs/design/expa-member-sync.md` (section 10).
- [x] **2.3 LCVP reach across the LC, and Edit details** (no hours: added after the demo
  was skipped; done 2026-12-22)
  - Tech Lead, 2026-12-22: an LCVP adds, extends, moves and tracks members and TLs in
    **any function** of their LC (`membership`, `team_member` and `kpi_record` edits go
    from `function` to `lc` scope). The rank rule still keeps them off other LCVPs and
    the LCP.
  - "Edit details" on the Members page (LCVP and above, not TLs): fix a mistake in
    position, function or dates. `POST /api/v1/members/{id}/correct`, with the Admin
    console's Correct rules (`_apply_correction` in `admin_people.py`): never to a
    position at or above your own; no function change once the membership has been in a
    team (the message points to Add member). The detail payload carries `canEditDetails`
    and `editOptions`.
  - Several roles at once stays possible: a second membership in another function of
    the same LC (e.g. oGX and BnM), added with Add member. Pinned by a test.

---

### Step 3: tracking and goal setting (6 h)

Built 2026-12-28. How it works and why: `docs/design/tracking-and-goals.md`. During
planning, the one-week form below became a **scorecard grid** (metrics × 6 weeks), and the
team table (the stretch goal) was built as well. The API changed to match.

- [x] **3.1 Tracking API**
  - `GET /api/v1/tracking/{membership_id}?end=&weeks=6` returns the metrics, the weeks
    (each marked editable or not), the values and the member's weekly goals.
    `PUT /api/v1/tracking/{membership_id}` takes only the changed boxes,
    `{changes: [{week, metric, value|null}]}` (null clears), one transaction, `source =
    self` or `leader`, audit-logged with keys only.
  - Team table: `GET /api/v1/tracking/teams`, `GET`/`PUT /api/v1/tracking/teams/{team_id}`.
  - Permission: own membership (within the edit window, D3), or the matrix grant plus the
    rank check (§3.4). An LCVP's grant is `lc` scope since 2.3. `record_kpi` still only
    takes the target membership's function's metrics.
  - Tests cover own, leader on lower rank, refused equal rank, refused other LC, a second
    save updating rather than duplicating, the edit window, future weeks, and weeks outside
    the membership.
- [x] **3.2 My tracking UI**: the scorecard grid. Function switcher (primary membership
  first, plus recently ended memberships whose weeks are still open), ‹ › one week at a
  time and "This week", as many weeks as fit, metrics grouped under headings, "Nothing to
  report" per week, arrow keys and Enter move between boxes, a tick on numbers that meet
  the weekly goal, Save sends only the changed boxes, asks before throwing away unsaved
  numbers.
- [x] **3.3 Track someone UI**: pick a person (the existing search), then the same grid for
  their membership. Saved as `leader`. **Plus the team table** (My team tab): one week, one
  row per person.
- [x] **3.4 Goals API**
  - `GET /api/v1/goals/targets`, `GET /api/v1/goals?level=&lcId=&functionId=&teamId=&membershipId=&start=&end=`
    and `PUT /api/v1/goals` (`{target, changes: [{metric, month, value, per}], weekChanges:
    [{metric, week, value}]}`). Week goals (`kpi_week_goal`, design doc D12a) replace the
    month's spread-out figure for one week only. An atomic upsert
    (`ON CONFLICT DO UPDATE` on `uq_kpi_goal_level_metric_month`), a range check on
    `value`, indexes on `kpi_goal`'s foreign keys. Who may set what: section 11, decisions
    D9–D10. Audit-logged.
  - Tests cover a VP setting a function goal, a TL setting team and member goals, refusals
    for a peer or another LC, and a member not being able to set their own.
- [x] **3.5 Set goals UI**: on Tracking, "Set goals" for a function, team or person below you
  (the same person search as 3.3), per month, or per week to set goals for specific
  weeks of one month. "My tracking" shows the member's own weekly goal next to each
  metric: the week's own goal where set, otherwise the month's spread out.

**Phase 2 (flagged, not built):** colouring against goal beyond the "meets the goal" tick,
editing a metric's heading in the Admin console, reminders for missing weeks, a
per-function self-reporting rule, CSV import of tracking (DEV-55), a server-side "people I
can track" search, the edit window as an admin setting, and "Set below: N" in the goal
editor (after 5.1).

---

### Step 4: EXPA sync (3 h)

Done 2026-12-29. How it works: `docs/exchange-data.md`; what EXPA returns:
`docs/expa-api.md`. Grew from the plan: **products are separate** (Tech Lead,
2026-12-29), so oGV, oGTa, oGTe and oGX (all products) each have their own metrics, and
EOIs are synced (monthly, from `conversion_v2`).

- [x] **4.1 Sync tables and client**
  - Tables `expa_count (lc_id, week_start, product, stage, applications, people)` and
    `expa_monthly (lc_id, month, product, measure, value)` (sign-ups and process times),
    migration `0009`. Aggregates only.
  - `app/services/expa_analytics.py`: `performance_v3` (unwrapping `response`) and
    `conversion_v2`. The token is a `SecretStr`, never in errors, and httpx's request logs
    are silenced (the token is in the URL).
  - The metric catalog gains `expa_ogta_*`, `expa_ogte_*` and `expa_ogx_*`; oGX moves off
    the GV-only numbers; opens and EOIs are shared by every exchange function.
- [x] **4.2 `make expa-sync`**
  - Default range: the previous and the current LC term, up to today (`--from`/`--to`
    to backfill, `--dry-run`). Fetches everything first, then replaces in one
    transaction; any failed call saves nothing. Prints e.g. "31 weeks, 7 months, 8 LCs +
    Australia, 283 EXPA calls, 16 offices not in the tool" (live dry run, 2026-12-29).
- [x] **4.3 Exchange read API**
  - `GET /api/v1/exchange/summary?start=&end=`: MC sees Australia and every LC, others
    their own LC. Crossing weeks split by days. `docs/exchange-data.md`.
- [x] **4.4 Unique people (added, Tech Lead 2026-12-29)**
  - `GET /api/v1/exchange/people?start=&end=` asks EXPA live for exactly the range (people
    can't be added up from stored weeks) and keeps the answer an hour. 503 if EXPA can't
    answer; the summary keeps working. Deployed, the API needs `EXPA_ACCESS_TOKEN`.

---

### Step 5: Data page (5 h)

Done 2026-12-29 (not yet committed). How it works: `docs/data-page.md`. Decisions (Tech
Lead, 2026-12-29):

- **Breakdown at every level:** Australia → LCs → functions → teams (plus "Not in a
  team") → members. A breakdown row opens that view; a breadcrumb moves back up.
- **Lower is better:** `attribute.lower_is_better` (migration `0010`) marks process
  times and broken exchanges, which are left out of the Productivity Score.
- **Productivity Score:** tracked numbers only (EXPA numbers have GvA but no score).
- **Goals fall through:** a level with no goal of its own uses the sum of the goals one
  level down, then the level below that, month by month.
- **LC view:** LC totals grouped by function.
- Presets end today, so a mid-month GvA compares like with like.

- [x] **5.1 GvA query**
  - `app/core/gva.py` (the maths), `app/repositories/analytics.py` (goals, actuals, who
    sees what, report, breakdown, series), `GET /api/v1/analytics/{gva,breakdown,series}`.
  - Tests check the sheet's formulas on hand-made examples (GvA = A/G, GAP = A − G,
    score = average GvA where G > 0), and that a person can't read a view outside their
    grant (403 before 404).
  - `make seed-demo` also makes up EXPA numbers, so a fresh database shows the
    Performance section.
- [x] **5.2 GvA tables**
  - `DataPage.tsx`: presets and custom dates, a table per function with the Productivity
    Score row, the performance table (Total (APL), People (PPL)) and conversion rates.
    GvA and the score are plain percentages, no labels or colours (Tech Lead,
    2026-12-29).
- [x] **5.3 Breakdown and chart**
  - Picking a metric shows it one level down and over time (`@mui/x-charts`): Actual solid,
    Goal dashed, with a "Show as table" alternative. Theme colours only.

---

### Step 6: SONA (6 h) — moved out of the MVP (2026-12-30)

Deferred to a later stage, possibly v2 (Tech Lead). The tasks stay here as the starting
point for that work. Nothing below is built.

- [ ] **6.1 SONA schema** (1 h)
  - `sona_question`, `sona_submission`, `sona_answer` as in section 9. Unique submission
    per (membership, month). `sona_question.month` null = core.
- [ ] **6.2 Seeded questions** (0.5 h)
  - 3 network, 3 for each of oGV / BnM / BD / FnG, 3 LCP. Number questions linked to
    `total_revenue` (FnG), `hr_size` (TM or LCP) and `new_contracts` (BD).
    **Waiting on:** real questions from OD/MCVPs. Placeholders are marked as such.
- [ ] **6.3 SONA API** (1.5 h)
  - `GET /api/v1/sona/form?month=` returns the questions for the signed-in person's
    memberships (network + function, or LCP only) and their draft.
  - `PUT …/form` saves a draft. `POST …/form/submit` locks it and writes linked numbers as
    the LC's monthly value (an LC-level `kpi_record` with `source = system`, attributed to
    the submitting membership, period = the month). Editable until the end of the next
    month.
  - `GET /api/v1/sona/compiled?month=&function=` returns all submissions in scope (MC:
    all LCs).
  - Done when: tests cover LCP gets only LCP questions, a VP gets network + their
    function, a linked number shows in the GvA query, and another LC can't read it.
- [ ] **6.4 SONA form page** (2 h)
  - A new "SONA" nav item for VPs, LCPs and MC. Month picker. **Left:** that month's GvA
    for the person's function (5.1) and EXPA numbers for exchange functions. **Right:** the
    questions (short, paragraph, number), Save draft, Submit (with confirmation).
- [ ] **6.5 MC compiled view** (1 h)
  - MC only: month + function picker, one card per LC with each respondent's answers. Read
    only.

---

### Step 7: Home (1 h, history) — done 2026-12-30

- [x] **7.1** `HomePage.tsx`: GvA tiles for a chosen month, the exchange snapshot and a
  6- or 12-month chart, all from the Data page's endpoints (`docs/home-page.md`).
  - Tech Lead, 2026-12-30:
    - the chart uses the Data page's series, and the old Home chart endpoint is retired;
    - members see their own numbers;
    - the chart covers the last 6 months, or 12, month by month, and a month can be
      picked;
    - the exchange snapshot is in.

---

### Step 8: EXPA sign-in and Settings (1 h)

- [ ] **8.1** Live EXPA production sign-in for the presenters' accounts (needs the demo
  host's https callback registered, or localhost if EXPA allows it). Confirm a presenter
  lands on Home with their seeded memberships.
- [ ] **8.2** Settings: the MC Functions screen saves through the backend.

---

### Step 9: rehearsal (1.5 h)

- [ ] **9.1** Run the demo script below end to end on a fresh `make bootstrap && make
  seed-demo && make expa-sync`. Fix only what breaks the script.

**Demo script (draft):**
1. Sign in as the MU oGV LCVP. Home shows this month's GvA and the oGV chart.
2. Tracking: enter last week's numbers. Data: the week updates GvA.
3. Data: the oGV performance table, real EXPA numbers against goal.
4. Switch to the MU LCP: the whole LC, every function's Productivity Score.
5. Switch to an MCVP: Australia-wide, the MU vs USYD breakdown.
6. Membership: add a member as MU LCP. Show that the MC can add to any LC.

---

### Waiting on someone else

| What | From | Blocks |
|---|---|---|
| Real SONA questions (network, per function, LCP) | OD / MCVPs | SONA, when it is picked up (moved out 2026-12-30) |
| Invalidating the tokens in the Apps Script | Tech Lead | Nothing, but do it now |
| Demo host and its https callback on the EXPA app | Tech Lead | 8.1 |
