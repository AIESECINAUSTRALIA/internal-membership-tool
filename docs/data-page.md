# The Data page: goal vs actual

The Data page answers "how is my LC, function or team doing over this date range?". It
replaces the old national sheet's Productivity and Performance dashboards (MVP step 5,
`docs/mvp-definition.md` sections 0A, 7 and 11). This page explains the rules behind
the numbers, for anyone who has to change or explain them.

Code:
- `backend/app/core/gva.py` has the formulas, with no database.
- `backend/app/repositories/analytics.py` has the levels, who may see what, and where
  numbers come from.
- `backend/app/api/v1/analytics.py` has the endpoints.
- The page itself is `frontend/src/pages/DataPage.tsx`.

## What a row shows

| Column | Meaning |
|---|---|
| **G** (Goal) | The goal for the range (see "Goals" below) |
| **A** (Actual) | What was recorded in the range (see "Actuals" below) |
| **GvA** | A ÷ G, as a percentage (130% = 1.3 times the goal). Only when the goal is above 0: a goal of 0 can't be divided by, and a negative NPS goal divided out means nothing |
| **GAP** | A − G |

**Productivity Score**, per function: the average GvA over that function's tracked
metrics with a goal above 0. This is the sheet's `AVERAGEIF(goal<>0, GvA)`.
- **Only tracked numbers count:** the active metrics people type into Tracking.
- EXPA and SONA numbers (performance, "lag" measures) get GvA in their own section, with
  no score.
- Metrics where **lower is better** are left out (Tech Lead, 2026-12-29).

**Lower is better.** For process times and broken approvals or realisations,
`attribute.lower_is_better` is true (`docs/data-model.md`). GvA is still A ÷ G, as in the
sheet; for these metrics 130% means 30% over the goal, which is bad news. That is why they
are left out of the Productivity Score.

**How numbers show:** GvA and the Productivity Score are plain percentages ("130%",
"90%"), with no On track / Behind label and no colour (Tech Lead, 2026-12-29). The
Performance table calls its actual column **Total (APL)** and its unique-people column
**People (PPL)**, EXPA's own words.

## Levels and views

A **view** is one level plus its ids:

| View | Numbers from | Breakdown (one level down) |
|---|---|---|
| **Australia** | every LC of type LC; the MC's own entity is not included, but can be opened as its own LC | LCs |
| **LC** | all the LC's members | functions |
| **Function** | the function's members in that LC | teams, plus "Not in a team" |
| **Team** | numbers recorded **while in that team** (`kpi_record.team_id`) | members |
| **Member** | their own numbers | none |

**In an LC or Australia view, every row is the LC's (or the country's) number** against
its goal. Rows are grouped under each function that uses the metric, so a metric two
functions share (Initial Contact for oGV and oGTa) appears in both groups with the same
numbers. Each group gets its own score. MC's imported goals are per LC, not per
function, which is why the LC view shows LC totals (Tech Lead, 2026-12-29). The
LC → function breakdown still shows each function's own share.

**Performance numbers (EXPA, SONA) belong to the LC.**
- A function view shows its LC's number and its LC's goal for the metrics that function
  uses.
- Team and member views have no performance section.
- Performance numbers only break down Australia → LCs.
- Australia's EXPA numbers come from the MC office's row (the national total).

**Who may open what** follows the `analytics_report` / `view` grant of each of a
person's memberships (`app/core/permissions.py`):
- `all` (MC) may open anything.
- `lc` (LCP) may open anything in their LC.
- `function` (LCVP, Team Leader) may open their function in their LC, its teams and its
  members.
- `team` may open their team and its members.

Members have no Data page. **Everyone may open their own member view**, whatever their
grant: Home uses it to show each person their own numbers (`docs/home-page.md`). A team
or member view has no performance numbers, so its breakdown and chart refuse EXPA and
SONA metrics with a 404 (they would otherwise read the LC's numbers). A view someone may not open is a **403 before any 404**, so
nobody can tell another LC's ids from made-up ones. The page opens on the widest view a
person's grants allow:
- MC: Australia.
- LCP: their LC.
- LCVP or Team Leader: their function.

## Goals

Goals are stored per month (`kpi_goal`). **Reports use monthly goals only.** Goals set
for specific weeks (`kpi_week_goal`) stay in Tracking, as decided in
`docs/design/tracking-and-goals.md` (D12a).

**Which goal a view compares against** (section 11), worked out per month:
1. A goal **set at that level** wins.
2. Otherwise, the goals **one level down, combined, recursively**:
   - LC → functions → teams → members;
   - a function's children are its teams, plus its members who are in no team that
     month;
   - a team's children are its members that month. A member who moves team mid-month
     belongs, for that month's goal, to the team they spent **most of the month** in
     (a tie goes to the later team), so their goal is never counted twice above team
     level. Their recorded numbers still count for the team they were in when recorded;
   - Australia is the sum of the LCs.
3. Nothing at any level: no goal (GvA shows "–").

How the level below is combined depends on the metric's `aggregation`:
- counts (`sum`) add up;
- averages (`average`) take the mean;
- latest-value metrics (`latest`, such as HR size) don't fall through. Only a goal set at
  that level counts.

Goals and actuals are worked out exactly and rounded to 2 decimals only for display,
after GvA and GAP: rounding a small prorated goal first would skew its GvA.

**Over a date range**, months count by their days inside it:
- **Counts:** the month's goal × days inside ÷ days in the month. 16–30 November is half
  of November's goal.
- **Averages:** the mean of the months' goals, weighted by their days inside.
- **Latest:** the goal of the last month in the range that has one.

## Actuals

From `kpi_record` (Tracking, and SONA-linked values), combined by the metric's
`aggregation`:
- **Counts:** a week that crosses the range's edge counts by its days inside. A week
  with 1 day inside counts 1/7 of its number. With nothing recorded, the actual is 0,
  as in the sheet.
- **Averages:** each record is weighted by its days inside the range. With nothing
  recorded, the page shows "No data".
- **Latest:** the record with the latest end. Ties go to the one recorded last, then
  the highest id.

Goals and actuals are cut by the same days, so a member exactly on pace shows 100% even
when the range ends mid-week. EXPA numbers come from the synced tables
(`docs/exchange-data.md`); unique people come live from `GET /api/v1/exchange/people`.

**Date presets end today:**
- "This month" runs from the 1st to today.
- "This term" runs from the start of the term to today, using an MC term for MC and an
  LC term for everyone else.
- "Year to date" runs from 1 January to today.

## Endpoints

All three take the same view and range:
- `level`: `australia`, `lc`, `function`, `team` or `member`. Leave it out for your
  default view.
- The ids that level needs: `lcId`, `functionId`, `teamId`, `membershipId`. A missing
  id is a 422.
- `start` and `end` (`YYYY-MM-DD`, at most a year, or a 422).

| Endpoint | Returns |
|---|---|
| `GET /api/v1/analytics/gva` | `target`, `path` (the breadcrumb), `productivity` (one group per function, with `score` and `lines`), `performance` (lines), `conversions`, `lastSyncedAt` |
| `GET /api/v1/analytics/breakdown?metric=` | The view's own line for the metric, and one row per child: `target` (`null` for "Not in a team"), `label`, `headcount`, goal, actual, GvA, GAP |
| `GET /api/v1/analytics/series?metric=` | `grain` (`week`, or `month` for EXPA sign-ups and process times) and `points` (`start`, `end`, `actual`, `goal`), each week clipped to the range |

A line looks like this:

```json
{"metricKey": "initial_contact", "label": "Initial Contact", "unit": "count",
 "aggregation": "sum", "lowerIsBetter": false,
 "goal": 20.0, "actual": 11.0, "gva": 0.55, "gap": -9.0,
 "category": "Outreach", "functionKeys": []}
```

`category` and `functionKeys` are for Home's metric picker (`docs/home-page.md`). This
page doesn't use them.
- `category` is the catalog heading.
- `functionKeys` is only filled on performance lines: the view's functions that the
  catalog links the number to. Tracked lines already sit in their function's group.
- Each productivity group also carries `homeMetricKey`, its Home chart default.

Member rows show names (people in scope may see them) and never emails. **Nothing on this
page can be exported.**

## Comparing metrics (the Metrics field)

Both Home's chart and this page's chart can show several metrics at once (Tech Lead,
2026-12-31). The **Metrics** field is a multi-select: each metric on the chart is a chip.
(A first version had a separate "Compare with" field; the Tech Lead asked for the metrics
field itself to take several.) The last chip can be removed too. There's no clear-all
button, so a full chart isn't wiped by one click.

- On this page the field sits above the chart. Its first chip is the metric selected in
  the tables, and the breakdown stays that one's. Removing the first chip makes the next
  one the selected metric. Removing the last one deselects it and leaves an empty graph
  ("No metric picked") until a metric is picked in the tables. Once a metric has been
  picked, the section stays on screen (keyboard focus stays in the field): while new
  numbers load, the old ones stay, marked "Updating…", and a failed load says "We couldn't
  load this metric's details."
- Picking another metric in the tables drops any compared metric it can't share a chart
  with (a process time with counts). It isn't brought back later.
- On Home it comes after **Function**: that function's metrics are listed first, by
  category, then other functions' metrics under each function's name. Here every group is
  a function.

- **Plain lines on one y-axis**, raw numbers. A small number (oGV Completed) looks flat
  next to a big one (Applications). The tooltip and the table still give exact numbers.
  There is never a second axis.
- **At most 8 metrics**, enough for the whole exchange funnel. **Show the whole funnel**
  charts a product's 8 stages (Applications → Completed) and selects Applications.
- **Only the same unit:** counts with counts. Process times (days), NPS and percentages
  never join counts.
- **Sales funnels stay apart:** Exchange and Partnerships metrics never share a chart.
  Marketing may join either, and exchange functions may join each other. A function with
  no group (President, MX, FnG, OD) compares only within itself. The groups are data
  (`chart_group`, `docs/data-model.md`).
- **What's offered:** every metric in the view's report, under its function. A metric that
  can't be added stays in the list, greyed, with the reason ("Different unit (days)",
  "Exchange and Partnerships can't be compared", "Only compares within its own
  function", "Up to 8 metrics"). That way people see why a metric they expect is missing.
- **Which function a metric counts as:** a metric linked to a sales funnel and to
  Marketing (oGV Applications) counts as the funnel's (`pickFor`), on both pages and
  whichever heading it was picked under. So oGV Applications added under BnM still can't
  join a Partnerships chart.
- A metric that can't be added is still reachable with the arrow keys, so keyboard and
  screen-reader users hear why.
- **No goal lines** once there's more than one metric; the table has each metric's
  actual, then each metric's goal.
- **Colours** come from the theme's `palette.chart`: 8 colours, checked for colour-blind
  readers. A metric keeps its colour while it stays on the chart, so removing one never
  repaints the others. Each line also has its own marker shape; the 8th is dashed too.
- **Weeks and months never mix.** EXPA sign-ups and process times only exist by month. If
  any compared metric comes back by month, the weekly ones are asked again by month.
- **Fetching:** one request per metric to `/analytics/series`, in parallel. No new
  endpoint. A series that fails is named ("We couldn't load EC Sat."), and the chart keeps
  the rest.
- **Not saved.** Another view, range or selected metric keeps the comparisons that still
  fit and quietly drops the rest. Saving a comparison would be homepage customisation (V2).
- Each productivity group in `/gva` carries `chartGroup` (`{"key": "exchange",
  "joinsAny": false}` or `null`).
- Code: `components/MetricsField.tsx`, `lib/metricChoices.ts` (the rules),
  `lib/useSeriesSet.ts` (loading), `components/data/MetricChart.tsx` (drawing).

## Not built yet (Phase 2)

- **"Set below: N"** in Set goals: the goals already set one level down. It can reuse
  this page's fall-through (`monthly_goals`).
- **A function view falling back up to the LC's imported goal** when the function has
  no goal of its own.
- **Exports, and the report builder.**
- **Saving a comparison**, editing chart groups in the Admin console, and comparing
  several views (LCs, teams) on one chart.
- **Unique people for oGX.** People can't be added up across products.
- **Week goals in reports.**
- **Editing `lower_is_better` in the Admin console.** It is seeded today.
