# Exchange data from EXPA (`make expa-sync`)

The tool shows each LC's outgoing exchange numbers next to its goals: opens,
applications, accepted, approved, realised and so on, plus sign-ups (EOIs) and process
times. They come from EXPA, AIESEC's global system. This page explains **our copy** of
them: what is stored, how the sync works, and how to run it.

What EXPA's APIs return, their key names and quirks, office ids and the live findings
behind every decision here: **`docs/expa-api.md`**. Read that first if you're changing
how EXPA is called.

Added in MVP step 4 (2026-12-29). Code:

| What | Where |
|---|---|
| The EXPA client (two calls, turning JSON into dataclasses) | `backend/app/services/expa_analytics.py` |
| The sync command | `backend/app/services/expa_sync.py` |
| The tables | `backend/app/models/exchange.py`, migration `0009` |
| Writing, reading, and the metric map | `backend/app/repositories/exchange.py` |
| The read endpoint | `backend/app/api/v1/exchange.py` |

---

## Why a copy, not a live call

A page showing a year of weekly numbers would need about 50 EXPA calls if it asked EXPA
every time it loaded. So `make expa-sync` copies the numbers into our database, and
pages read the copy (MVP section 0A, item 5).

The copy holds **counts and days only**:
- no names;
- no EXPA person ids;
- no per-application rows.

That is why it may live on every environment, dev included, unlike member data. The
national sheet's Apps Script did the same job; this replaces it.

The copy is only as fresh as the last sync. The summary endpoint reports `lastSyncedAt`.
For the demo the sync is run by hand; a schedule (a Cloud Run Job) is v1.

---

## What is stored

Two tables. `docs/data-model.md` lists their columns and checks.

**`expa_count`: the weekly funnel.** One row per LC, Monday–Sunday week, product and stage.

- **Products:** GV, GTa, GTe. Opens use `ALL`, because EXPA doesn't split opens by product.
- **Stages:** open, applied, accepted, approved, approval_broken, realised,
  realisation_broken, finished, completed.
- **`applications`** is what reports add up. `people` (unique people) is true for that
  one week only, so it is never added across weeks.

**`expa_monthly`: sign-ups and process times.** One row per LC, month, product and measure.

- **`sign_ups`:** the EOIs. Always product `ALL`, because a person signs up to AIESEC, not
  to a product. They are monthly only: weekly sign-ups would cost an EXPA call per LC per
  week.
- **Process times** (`open_to_applied`, `applied_to_accepted`, `accepted_to_approved`), in
  days:
  - stored per product, and for `ALL` (EXPA's own figure across all products);
  - empty means EXPA had no data that month (EXPA sends 0.0 for that).

**The MC's row is Australia.** It holds EXPA's national total. That includes offices that
have since closed, so it can be a little more than the LCs added up.

### Which number each metric reads

The `expa_*` metrics in the catalog (`backend/app/seeds/seed_metrics.py`) are where
goals point. `EXPA_METRIC_SOURCES` in `app/repositories/exchange.py` maps each one to
the stored cells; it is the only place that knows.

| Metric | Function (owner) | Reads |
|---|---|---|
| `expa_eoi` "EOIs" | marketing variants own it; every exchange function sees it | `expa_monthly`, ALL, `sign_ups` |
| `expa_ogv_open` "Opens" | every exchange function owns it; marketing sees it | `expa_count`, ALL, `open` |
| `expa_ogv_<stage>`, `expa_ogv_pt_*` | oGV | GV |
| `expa_ogta_<stage>`, `expa_ogta_pt_*` | oGTa | GTa |
| `expa_ogte_<stage>`, `expa_ogte_pt_*` | oGTe | GTe |
| `expa_ogx_<stage>`, `expa_ogx_pt_*` | oGX | counts: GV + GTa + GTe added up; process times: ALL |

How the products split (Tech Lead, 2026-12-29):
- LCs with separate oGV and oGT VPs see their own product's numbers.
- An LC with one oGX function (no oGT VPs) sees all products combined.
- `expa_ogv_open` keeps its old key because MC's goals point at it, and keys never
  change. It counts opens for every product.
- Marketing also sees oGV applications, because MC's goal sheet lists "# GV Apps" under
  BnM.

---

## How the sync works

For a date range, the sync:

1. **Makes one `performance_v3` call per Monday–Sunday week** on the MC's EXPA office
   (1591). One answer holds the national total and every LC.
2. **Makes four `conversion_v2` calls per month, for each office** (the MC included):
   - one for all products: sign-ups and the ALL process times;
   - one each for GV, GTa and GTe: their process times.
3. **Writes only once everything has been fetched,** in one transaction. For each week
   and month covered, every LC's rows are **replaced**:
   - a cell EXPA didn't mention is stored as 0, so an earlier number can't linger;
   - re-running a range gives the same rows, never extra ones.

**If any call fails, nothing is saved.** The command says why and exits with code 1. A
failure can be an HTTP error, no answer, or an unexpected shape. An answer that is
"successful" (HTTP 200) but has none of the expected counts also counts as a failure:
otherwise it would overwrite every LC's numbers with zeros.

- Weeks that start after today are skipped.
- The current week and month are partial, and the next sync overwrites them.
- An LC is matched to EXPA by `lc.expa_office_id`. LCs without one are skipped.
- EXPA offices with no LC in the tool (closed ones, and EXPA's fake "MC Australia" 2460)
  are counted and ignored.

---

## Running it

You need an EXPA dev token in `.env` (`EXPA_ACCESS_TOKEN`); `docs/expa-api.md`
("Credentials") explains which token to use where. Then:

```bash
make expa-sync args=--dry-run                      # fetch and report, save nothing
make expa-sync                                     # previous + current LC term, to today
make expa-sync args="--from 2026-01-01 --to 2026-05-31"   # backfill a range
```

**The default range** runs from the start of the previous LC term to today. On 29 Dec
2026 that is 1 Jun 2026 onward: 31 weeks and 7 months.
- That is about 280 EXPA calls and takes about 3 minutes. A progress line prints every
  25 calls.
- If no LC term covers today, give `--from`.

**Output** is a summary only, e.g.:

```
31 weeks, 7 months, 8 LCs + Australia, 283 EXPA calls, 16 offices not in the tool
```

If an LC with an office id never appears in EXPA's answers, it is named on a second
line. Check its `expa_office_id`.

**Never** paste the token, or a URL containing it, into a chat, ticket or log. The
command prints neither.

### After running migration 0009 on an existing database

Migration 0009 moves oGX off the GV-only numbers. The new oGTa, oGTe and oGX metrics
are added by the seed, which only adds, so run `make seed` once after `make migrate`.
Until then, oGX has no funnel metrics.

A function goal oGX had set in the app on a GV-only number stays stored but no longer
counts. Set it again on the oGX metric.

---

## Reading it: `GET /api/v1/exchange/summary?start=&end=`

**Who sees what** comes from the viewer's acting membership, never from the request:
- **someone in the MC** sees Australia first, then every LC with an EXPA office id, A–Z;
- **everyone else** sees only their own LC.

The numbers are LC totals, so every allocated member may see their own. Not allocated:
403. Signed out: 401.

**Ranges:** at most a year. `end` before `start`, or longer than a year: 422.

- A week crossing the range's edge counts by days. Mon 28 Dec – Sun 3 Jan has 3 of its
  7 days in January, so 3/7 of it goes to a January range.
- **The current week and month count in full for the days they cover.** A row only holds
  numbers up to the day it was synced (`synced_at`). So a range ending today gets all of
  this week's numbers so far, not 2/7 of them.
- Totals are rounded to whole applications at the end.
- Sign-ups are prorated by the days of the month inside the range.
- Process times are averaged over the months touched, weighted by their days inside the
  range, skipping months with no data.

**Response:**

```json
{"start": "2026-12-01", "end": "2026-12-31", "lastSyncedAt": "2026-12-29T01:00:00Z",
 "offices": [{"lcId": 1, "name": "…", "shortCode": "MU", "isAustralia": false,
              "opens": 7, "signUps": 14,
              "funnel": [{"product": "GV", "stage": "applied", "applications": 12}, "…"],
              "processTimes": [{"product": "GV", "measure": "open_to_applied", "days": 3.5}, "…"]}]}
```

`funnel` always lists every product and stage, including zeros. oGX's numbers aren't
listed separately: add the three products together, as the metric map does.

---

**On the Data page** (step 5), the same summary feeds the goal-vs-actual tables:
`app/repositories/exchange.py::metric_values` turns one office's summary into a value per
`expa_*` metric, using the metric map above (`docs/data-page.md`).

## Unique people: `GET /api/v1/exchange/people?start=&end=`

Every stage has two numbers: **applications** (APL: one person can have several) and
**unique people** (PPL). The summary above gives APL. PPL needs its own endpoint because
it can't be built from the stored weeks.

**Why it can't be stored.** EXPA counts people uniquely within one call, and the sync
makes one call per week:
- someone who applied in two weeks is in both weeks' counts;
- adding weeks would count them twice;
- the stored rows hold no names, so we can't remove the repeats.

So the endpoint **asks EXPA for exactly the range being viewed** (Tech Lead, 2026-12-29).
One `performance_v3` call on MC Australia returns every LC.

- **Same scope and range rules as the summary:** MC sees Australia first, then every LC;
  everyone else sees their own LC. Bad range 422, not allocated 403, signed out 401.
- **The answer is kept for an hour** in the API's memory (`app/services/exchange_people.py`),
  so a page many people open makes one EXPA call. The response's `fetchedAt` says when
  EXPA was asked. Only national aggregates are kept; scope is applied afterwards.
- **If EXPA can't answer, it's a 503** ("Unique people aren't available right now: …"):
  no token on the server, the MC has no EXPA office id, EXPA down or too slow (15 s), an
  HTTP error, or an answer in the wrong shape.
  Applications (`/summary`) keep working, because they come from our database. A failure
  is not cached, so the next view tries again.
- **No database connection is held while EXPA answers:** the endpoint reads what it
  needs, ends the transaction, then calls EXPA.
- **Each new range is a call on the shared MC token.** The frontend should wait until a
  range is picked (not call on every date-picker change) and show applications without
  waiting for people.
- **Every product × stage after opens** is listed, 0 where EXPA had nobody. EXPA has no
  people count for opens. Sign-ups are already people, and adding months of sign-ups is
  correct (a person signs up once), so they stay in the summary.
- **Live check, 2026-12-29:** MU GV in November 2026 had 13 applications from 10 people.
  Accepted, approved and realised were 6, 9 and 3 for both, so people mostly differ at
  the applied stage.

**On a deployed environment** the API itself now calls EXPA. The Cloud Run API service
needs `EXPA_ACCESS_TOKEN`, from the shared MC EXPA account, as a Secret Manager secret
(add it when the secrets script for DEV-80 is written). Without it, this endpoint answers
503 and everything else works.

The weekly `people` the sync stores stay exact for one single Monday–Sunday week. Nothing
reads them yet.

## Not built yet

- **A scheduled sync** (v1): a Cloud Run Job, with the token from the shared MC EXPA
  account in Secret Manager.
- **The Data page's funnel table and goal vs actual** (MVP steps 5.1 and 5.2). They read
  these tables through `EXPA_METRIC_SOURCES`.
- **Made-up exchange numbers in `make seed-demo`** for developers without a token (step 5).
- **Remote realisations, and later process times** (realised → finished …): EXPA has them,
  and we don't store them yet.
