# EXPA APIs: what we know

EXPA is AIESEC's global system: people, offices (LCs, MCs), positions and exchange
applications. AIESEC International runs it. This tool talks to it in three ways:
- people **sign in** with their EXPA account;
- we read **office and position data** from its GraphQL API;
- we read **exchange numbers** from its Analytics API.

This page collects everything we have learnt about those APIs, mostly by calling them,
because EXPA's own guides are dated 2024 and don't match the live API in places. Read it
before writing code that calls EXPA, and add to it when you find something new.

- What we found was checked live on 2026-12-07, 2026-12-24 and 2026-12-29 with an MC-level
  dev token.
- Every check printed **counts and key names only**, never names, emails or ids of people.
  The numbers below are national or LC totals, kept as examples of scale.

Related docs:

| Topic | Doc |
|---|---|
| Sign-in flow, sessions, EXPA app setup per environment | `docs/auth.md` |
| The shared EXPA developer account, who approves apps | `docs/external-services.md` |
| Real memberships from EXPA (`memberPositions`), proposal and findings | `docs/design/expa-member-sync.md` |
| What the MVP uses EXPA numbers for | `docs/mvp-definition.md`, sections 0A and 3 |

AIESEC's developer guides (`aies.ec/developer-guides`) are AIESEC International's
material. **Don't commit copies** of them to this repo.

---

## 1. Credentials

There are two different kinds. Both live in `.env` locally and in Secret Manager when
deployed. Never commit them, paste them into a chat or ticket, or print them.

| Variable | What it is | Used for |
|---|---|---|
| `EXPA_CLIENT_ID`, `EXPA_CLIENT_SECRET` | Our OAuth app's credentials (one production app, used by dev and prod) | Sign-in only (`docs/auth.md`) |
| `EXPA_ACCESS_TOKEN` | A **dev token**: an access token belonging to one EXPA account | Reading GraphQL and Analytics data (scripts, the exchange sync) |

- **A dev token sees exactly what its owner sees in EXPA.** An MC account's token sees all
  of Australia; an LC member's sees only their LC.
- **Locally**, a developer's own token is fine for exploring.
- **Deployed**, the token must come from the **shared MC EXPA account**, never a personal
  one. Otherwise the data stops when that person leaves or changes role.
- **Not known yet:** whether dev tokens expire, and how often. If the sync starts getting
  HTTP 401, make a new token on the shared account and replace the secret.
- The sign-in flow uses the person's own EXPA token once, to ask who they are, then throws
  it away (`docs/auth.md`). Data reads don't use people's sign-in tokens; that is a
  post-demo option.

**The Analytics API takes the token as a URL query parameter** (`?access_token=…`). That
means any URL you print or log contains it. Code calling it must:

- never print the request URL, or an `httpx` exception's text (it includes the URL);
- set the `httpx` and `httpcore` loggers to WARNING, because httpx logs every request URL at
  INFO.

GraphQL takes the token in the `Authorization` header, which is safer but still must not
be logged.

---

## 2. Endpoints

| Service | Production (dev and prod) | Staging (not used) |
|---|---|---|
| OAuth (sign-in) | `https://auth.aiesec.org` | `https://auth-staging.aiesec.org` |
| GraphQL (GIS) | `https://gis-api.aiesec.org/graphql` | `https://staging-jruby.aiesec.org/graphql` |
| Analytics | `https://analytics.api.aiesec.org/v2/applications/analyze.json` | not tried |

- The Analytics URL is **not formally documented**. It is copied from the request EXPA's
  own analytics page makes, and the national sheet's Apps Script uses the same one.
- If it stops working, open `expa.aiesec.org/analytics` with the browser's Network tab,
  find the `analyze.json` request, and set `EXPA_ANALYTICS_URL` to match.
- Staging and production are separate systems. Staging has test data, so real exchange
  numbers only come from production. They are aggregates, so they may be stored on dev.
  Dev signs in through production too (`docs/auth.md`, "EXPA backend setup").

---

## 3. GraphQL

`POST` a JSON body `{"query": …, "variables": …}` with header `Authorization: <token>`. A
failed query can still be HTTP 200 with an `errors` array, so always check `errors`.

| Query | What it returns | Used by |
|---|---|---|
| `currentPerson { id aiesec_email current_offices { id name tag } }` | Who the token belongs to | Sign-in (`id`, `aiesec_email`), and checking a dev token |
| `committee(id) { id name tag suboffices { id name tag } }` | An office and the offices under it | Finding LC office ids |
| `memberPositions(filters: { office_id }, pagination: { per_page })` with `paging { total_items }` | People's positions in an office | Counts only so far; findings in `docs/design/expa-member-sync.md` |
| `allOpportunityApplication` | One row per exchange application | **Not used**: personal data, and the exchange pipeline is Phase 2 |

`person.email` in EXPA is a relay address (`…@inbound.aiesec.org`); the real AIESEC
address is `aiesec_email`.

### Office ids

| Office | EXPA id | Notes |
|---|---|---|
| MC Australia | **1591** | Typed MC. One Analytics call on it returns every LC below it |
| University of Melbourne (MU) | 1496 | Active LC |
| RMIT | 1702 | Active LC |
| UNSW | 590 | Active LC |
| University of Sydney (USYD) | 656 | Active LC |
| Macquarie (MQ) | 1534 | Expansion |
| Monash (MON) | 610 | Expansion |
| UTS | 2852 | Expansion |
| UWA | 671 | Expansion |
| Murdoch (MUR) | 3909 | Expansion, not seeded |
| "MC Australia" | 2460 | An office **typed LC** with no exchange numbers. Not the real MC |

The rest of the 24 sub-offices are marked `[Closed]`. We store an LC's id in
`lc.expa_office_id` (`docs/data-model.md`).

---

## 4. Analytics: `performance_v3` (exchange numbers by period)

**What it answers:** for a date range and an office, how many applications reached each
stage, per product. It also returns one block for every office below it.

### Request

```
GET https://analytics.api.aiesec.org/v2/applications/analyze.json
    ?access_token=<token>
    &start_date=2026-12-14
    &end_date=2026-12-20
    &performance_v3[office_id]=1591
```

- **`end_date` is inclusive.** Two single-week calls (11 + 1 GV applications) add up to
  one 14-day call over the same days (12), checked 2026-12-29. So one call per
  Monday–Sunday week, with `end_date` = the Sunday, covers every day exactly once.
- The counts are **events in the range**: an application counts as "approved" in the week
  it was approved.

### Response

```json
{
  "response": {
    "o_applied_7": {"doc_count": 92, "applicants": {"value": 44}},
    "open_ogx": {"doc_count": 63},
    "applied_total": {"doc_count": 100, "applicants": {"value": 48}},
    "1496": { "...the same 144 keys for MU..." },
    "656":  { "..." }
  },
  "cached_at": "…",
  "is_cached_response": true
}
```

- **The counts are wrapped in `response`.** The 2024 guide shows them unwrapped, so
  accept both.
- `cached_at` and `is_cached_response`: EXPA may serve a cached answer. We haven't seen this
  cause stale numbers, but a sync that re-reads recent weeks covers it.
- **Keys that are all digits are sub-offices** (office ids). Each sub-office block has the
  same 144 keys as the top level.
- **A cell** is `{"doc_count": <applications>, "applicants": {"value": <unique people>}}`.
  - `doc_count` counts applications; one person can have several.
  - `applicants.value` counts unique people **within this call only**. Adding weeks
    together double-counts people, so only `doc_count` can be summed across periods.
    For unique people over a month or a term, ask for that exact range: the tool does
    this live (`GET /api/v1/exchange/people`, `docs/exchange-data.md`).
  - A missing cell means 0.

### Keys

`o_` = outgoing, `i_` = incoming. The number at the end is the **product**:

| Code | Product | Our function |
|---|---|---|
| 7 | Global Volunteer (GV) | oGV |
| 8 | Global Talent (GTa) | oGTa |
| 9 | Global Teacher (GTe) | oGTe |
| 1, 2, 5 | Old products | none (always 0) |

| Key pattern | Stage | Notes |
|---|---|---|
| `o_applied_<p>` | Applied | |
| `o_an_accepted_<p>` | **Accepted**. Use this one | The Apps Script and the national sheet use it |
| `o_matched_<p>` | Matched | Higher than accepted (38 vs 26 over 8 weeks). Not used |
| `o_approved_<p>` | Approved (APD) | |
| `o_approval_broken_<p>` | Approval broken | |
| `o_realized_<p>` | Realised (RE) | |
| `o_realization_broken_<p>` | Realisation broken | |
| `o_finished_<p>` | Finished | |
| `o_completed_<p>` | Completed | |
| `o_remote_realized_<p>` | Remote realised | Not used yet |
| `open_ogx` | **Opens** (outgoing, all products) | `doc_count` only, no `applicants`. **Not split by product** |
| `open_o_programme_<p>` | Something other than opens (2 against 63 over the same 8 weeks) | **Don't use** for opens |
| `open_icx`, `open_i_programme_<p>` | Incoming opens | Have a `total_openings` key; incoming is out of scope |
| `<stage>_total` (`applied_total`, `an_accepted_total`, …) | All products | Equals the sum of the outgoing cells today, but may include incoming, so sum the `o_` cells yourself |
| `i_<stage>_<p>` | Incoming | Out of scope (spec: incoming functions are Phase 2) |

**Combined oGX = the sum of products 7, 8 and 9.** `applied_total` 100 = 92 + 3 + 5
(national, 2 Nov–27 Dec 2026).

**Scale** (national, 2 Nov–27 Dec 2026): 63 opens, 92 GV applications, 26 accepted, 27
approved, 20 realised. GTa and GTe had a handful of applications and almost nothing after.
Most of Australia's exchange is GV.

---

## 5. Analytics: `conversion_v2` (sign-ups and process times)

**What it answers:** for people who **signed up** in a date range, how many went on to each
stage, and how long each step took on average. Process times on the national sheet come
from here.

### Request

```
GET https://analytics.api.aiesec.org/v2/applications/analyze.json
    ?access_token=<token>
    &start_date=2026-11-01
    &end_date=2026-11-30
    &conversion_v2[office_id]=1496
    &conversion_v2[status]=sign_up
    &conversion_v2[type]=person
    &programmes[]=7
```

- `programmes[]` picks a product. **Leave it out for all products** (HTTP 200, checked
  2026-12-29).
- **No sub-office blocks**: one call covers one office. Getting every LC means one call per
  LC.
- The Apps Script calls it once a month per LC, for GV.

### Response

```json
{
  "analytics": {
    "sign_up_count": {"applicants": {"value": 14}},
    "applied_count": {"doc_count": 7, "applicants": {"value": 6}},
    "matched_count": {"doc_count": 3, "applicants": {"value": 3}, "meta": {}},
    "approved_count": {"doc_count": 2, "applicants": {"value": 2}, "meta": {}},
    "realized_count": {"…": "…"}, "finished_count": {"…": "…"}, "completed_count": {"…": "…"},
    "sign_up_to_applied_time": 3.681,
    "applied_to_matched_time": 2.517,
    "matched_to_approved_time": 13.544,
    "approved_to_realized_time": 0.0,
    "realized_to_finished_time": 0.0,
    "finished_to_completed_time": 0.0
  }
}
```

(The shape is real; the counts other than the times and sign-ups are illustrative.)

- **No `response` wrapper** here, unlike `performance_v3`.
- **Times are in days**, as decimals.
- **0.0 means "no data"** (no one reached that step), not "instant". GTa and GTe show 0.0
  wherever they had no applications. Store it as empty, not 0.
- **Sign-ups** (`sign_up_count.applicants.value`) are **the same whatever `programmes[]`
  says** (MU, November 2026: 14 for GV, GTa, GTe and all). A person signs up to AIESEC,
  not to a product. This is the "EOI" (expression of interest, formerly "sign-up") number
  on MC's goal sheet.
- **The `*_count` values are a cohort**, not events in the range: people who signed up in
  the range and later applied, and so on. For November, MC's GV `applied_count` was 30
  while `performance_v3` counted 61 GV applications that month. **Use `performance_v3`
  for funnel counts**, and `conversion_v2` only for sign-ups and process times.

**Which times the national sheet shows:**

| Sheet label | EXPA key |
|---|---|
| Process Time OPEN → APP | `sign_up_to_applied_time` |
| Process Time APP → ACC | `applied_to_matched_time` |
| Process Time ACC → APD | `matched_to_approved_time` |

EXPA measures "App→Acc" to *matched*, while the funnel counts *an_accepted*. That is how
the existing sheet does it, and we keep it so numbers stay comparable.

---

## 6. Exploring EXPA yourself

`backend/scripts/expa_explore.py` is a read-only script that prints counts and key names
only. Put your dev token in `.env` as `EXPA_ACCESS_TOKEN`, then:

| Command | What it prints |
|---|---|
| `make expa-explore` | Whose token it is, the offices under MC Australia, the funnel for the last 180 days, member-position totals |
| `make expa-explore args=--sync-probe` | Every Analytics key with its national count, whether two weeks add up to one 14-day call, and `conversion_v2`'s keys and times for MU last month |

When you extend it, keep the rules:
- print counts and key names only;
- never print a URL or exception text from an Analytics call;
- never print names, emails or person ids.

---

## 7. Still unknown

- Whether dev tokens expire, and how long they last.
- Rate limits. A run of about 300 calls (the planned sync's default: two terms of weekly
  calls, plus monthly calls per LC and product) has not been tried yet.
- What `open_o_programme_<p>` counts.
- Whether `*_total` includes incoming applications once an LC has some.
- Whether the Analytics API works against EXPA staging.
- GV sign-ups per product: EXPA doesn't seem to split sign-ups by product, so the sheet's
  "# GV SUs" may really be all sign-ups.
