# Home: one month at a glance

Home is the first page everyone sees after signing in (spec §2A.4). It answers "how am I,
or my team, function or LC, doing this month?" in one screen. It was built in MVP step 7
(`docs/mvp-definition.md`). This page explains what it shows and why, for anyone who
changes it or has to explain it.

Code:
- `frontend/src/pages/HomePage.tsx` is the page.
- `frontend/src/components/home/` has the tiles (`GvaTiles`) and the exchange snapshot
  (`ExchangeSnapshot`).
- `frontend/src/lib/homeMonths.ts` has the month rules.
- `frontend/src/lib/exchangeSnapshot.ts` picks the funnel out of a report.
- The numbers come from the Data page's endpoints (`backend/app/api/v1/analytics.py`).
  Home has no endpoint of its own.

## Where the numbers come from

**Home shows the Data page's numbers, nothing else** (Tech Lead, 2026-12-30). It calls the
same two reads:
- `GET /api/v1/analytics/gva` for the chosen month (the tiles and the snapshot);
- `GET /api/v1/analytics/series?grain=month` for the chart.

So Home and the Data page always agree. Every rule for goals, actuals, GvA, weeks that
cross two months, and who may see what is in `docs/data-page.md`.

This replaced the first Home chart (`GET /api/v1/home/chart`, `docs/home-chart.md`),
which had its own query. It counted a week that crosses two months entirely in the month
it starts, so its totals could differ from the Data page's. It was removed.

## Whose numbers

| Who | Home shows |
|---|---|
| MC | Australia |
| LCP | their LC |
| LCVP, Team Leader | their function in their LC |
| Member | **their own numbers** against their own goals |

- **Everyone but members** sees the Data page's default view (`default_target` in
  `backend/app/repositories/analytics.py`). This means a Team Leader sees their
  function, not just their team: Home and the Data page open on the same view.
- **Members have no Data page**, so Home asks for their own member view. Everyone may open
  their own member view (`can_view`), whatever their Data page grant, because seeing your
  own records is already allowed. A member never sees anyone else's numbers.
- A member or team view has **no EXPA or SONA numbers**. Those belong to the LC. The
  report leaves them out, and the chart and breakdown refuse them (404), so a member can't
  read their LC's exchange results through their own view.

## The month

- A **month picker** chooses the month; it opens on this month (`components/MonthPicker.tsx`,
  Tech Lead, 2026-12-31).
  - It reads ‹ › [December 2026 ▾], and it is the month's heading (an h2), so the month
    isn't shown twice. The view's name ("RMIT University") sits under it.
  - Nothing moves while stepping through months. Both arrows sit on the left, and the
    label keeps the width of the longest month name ("September 2026"), measured from the
    text in the theme's font, not a guessed pixel value. The year uses equal-width digits.
    Disabled arrows stay in place, greyed.
  - On phones the label uses the theme's h4 size, so it fits on one line at 375px. At
    320px it drops under the arrows instead of spilling out of the card.
  - The arrows step one month; the label opens a year with ‹ › and a 3 × 4 grid of months,
    plus "This month". Changing the year only changes the grid.
  - Months the chart already shows with no number at all are greyed but can still be
    picked. Only the chart's metric is known, nothing extra is fetched, and 0 counts as a
    number.
  - Keyboard: Tab, Enter, and Escape to close, with focus back on the label.
  - It replaced a dropdown of every month, which grew long, covered the exchange table,
    and was slow to scan.
- **The current month runs to today**, as on the Data page: goals are prorated to the same
  day as the numbers, so a mid-month GvA is fair. Past months run from the 1st to the last
  day.
- The picker reaches back 24 months (this month and the 23 before it) and never forward.
  For anything older, or any other range, there's the Data page.
- Picking a month on the chart (clicking a point, or its row's "Show this month" button in
  the chart's table) chooses it too.
- **While a new month loads**, the old numbers stay, with "Still showing December 2026.
  Updating the numbers for November 2026…". The picker (the heading) already shows the new
  month, so that line says which month the numbers on screen belong to.

## The tiles

- **Function, team or member view:** a Productivity Score tile, then one tile per tracked
  metric: the number, then "Goal X · GvA Y%".
- **LC or Australia view:** one tile per function, with that function's Productivity
  Score.
- Numbers show as on the Data page: plain percentages, "–" where there's no goal or GvA.
  Nothing relies on colour.
- The number of tiles isn't capped (an exchange function has several metrics); they wrap
  in a grid.
- Anyone with a Data page gets an **Open the Data page** link.

## The exchange snapshot

For each exchange product, the month's **Applications → Accepted → Approved → Realised**,
with Total (APL) and GvA for each stage, and the conversion rate between stages.

- The four stages are the ones the report's conversion rates already join
  (`conversions` in `backend/app/core/gva.py`), so every rate shown comes from the backend.
- A product shows only when its **Approved** number is in the view. Marketing views only
  carry oGV applications, so they get no snapshot rather than a mostly empty row.
- Members and teams have no exchange numbers, so they get no snapshot.

## The chart

- The picked metrics (up to 8), **month by month** (the Data page's `MetricChart`). One
  metric shows actual against goal; several show actuals only.
- While a new set of metrics loads, the lines already on screen stay, marked "Updating the
  chart…", so the chart and its table view don't flash away. A metric that fails to load
  is named in a message and left off the chart; the others still show.
- **6 months** by default, **12** with the switch; the window always ends with the
  current month.
- **Pick a function, then one or more metrics** (Tech Lead, 2026-12-31;
  `components/home/MetricPicker.tsx` and `components/MetricsField.tsx`, grouping in
  `lib/metricChoices.ts`).
  - **Function** only shows when the view covers several functions (an LC or Australia).
    A function, team or member view has one, so only **Metrics** shows. Picking a function
    starts the chart again on its default (below), else the view's default, else its first
    metric.
  - **Metrics** is a multi-select: each metric on the chart is a chip with its full name.
    Up to 8 share one chart. Removing the last chip leaves an empty graph (the period's
    months, no lines, "Pick a metric to show it here") until a metric is picked; nothing
    is fetched meanwhile. Switching **Function** starts again on that function's default. **Show the whole funnel** charts
    an exchange product's 8 stages. The rules for what may go together (same unit only,
    Exchange and Partnerships kept apart, no goal lines) are in `docs/data-page.md`,
    "Comparing metrics". Home always charts by month.
  - The list shows the function's own metrics first: its tracked ones plus the EXPA and
    SONA numbers the catalog links to it (EOIs and Opens show under every exchange function
    and Marketing). Then come other functions' metrics, under each function's name, greyed
    with the reason when they can't join. Only metrics in the report the person can see are
    listed, and nothing extra is fetched for the list.
  - The function's own metrics are grouped by catalog category (`attribute.category`:
    Outreach, Social…). Exchange and Process times come last. Exchange runs in funnel order
    (EOIs, Opens, Applications, Accepted, Approved, Approvals Broken, Realised, Realisations
    Broken, Finished, Completed), so each broken number comes right after its stage.
  - Inside a product's own function the product is dropped from the list ("Applications"
    under oGV). Under Marketing it stays ("oGV Applications"). Chips and the chart title
    always show the full name.
  - Typing filters by name, group, function or EXPA abbreviation (APL, ACC, APD, RE).
    Nothing matching says "No metrics found". The list is about 320px tall and scrolls
    under sticky group headings. Keyboard: arrows, Enter adds, Escape closes, Backspace
    removes the last chip.
- **The pick is not saved.** Remembering it would be homepage customisation, which is V2
  (spec §2A.4).
- "Show as table" gives the same points as a table, as everywhere else (WCAG).

### Each function's default metric

The chart opens on the metric in **`home_chart_default`** for the view's function
(`docs/data-model.md`). It's data, not code, so changing it doesn't need a deploy.
- The report names it as `homeMetricKey` (`home_metric_key` in the analytics repository).
- A default that has since been retired counts as none (`resolve_home_chart_kpi`).
- LC and Australia views span every function, so they have no single default. Each
  function group in the report carries its own (`homeMetricKey` on the group), which the
  chart opens on when that function is picked.
- The seeded defaults are `HOME_DEFAULTS` in `backend/app/seeds/seed_metrics.py`
  (exchange functions: EC Sat).
- There's no Admin screen for them yet. Who sets them is still open (`docs/home-chart.md`,
  question 6).
