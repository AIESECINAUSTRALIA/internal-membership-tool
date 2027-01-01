# Tracking and goals

**Status:** built for the MVP (step 3 in `docs/mvp-definition.md`), 2026-12-28.

This doc explains how people enter their weekly numbers (KPIs) and how leaders set goals,
and why it works this way. It assumes you've never seen the project before. The schema is in
`docs/data-model.md` (`kpi_record`, `kpi_goal`). The product rules come from the spec
(`docs/membership-tool-requirements-spec.md` §2A.6 and §3.4) and the MVP definition
(sections 6 and 11).

## What it does

The **Tracking** page has up to four tabs. Each one only shows if your permissions allow it:

| Tab | Who sees it | What it's for |
|---|---|---|
| **My tracking** | Everyone with an active membership | Your own numbers, one membership at a time (your primary one first) |
| **Track someone** | Anyone who may record numbers for people below them | One person's numbers, in the same grid |
| **My team** | Team leaders, VPs, LCPs and MC (when there's a team to track) | A whole team's numbers for one week, often filled in during the weekly team meeting |
| **Set goals** | Anyone with a `kpi_goal` or `function_goal` grant | Monthly goals for a function, a team or one person |

**The scorecard grid** (My tracking, Track someone) has a row per metric and a column per
week, Monday to Sunday. It opens on the weeks up to this one, with this week shaded, plus
each row's weekly goal. It shows as many weeks as fit (up to 6, one on a phone). ‹ and ›
move it one week at a time, and "This week" jumps back.

**The team table** (My team) has a row per person and a column per metric, for one week.

**The goal editor** (Set goals) has a row per metric and a column per month of the term.

## Why it looks like this (research, 2026-12-28)

Before building, we looked at how other tools handle weekly numbers and goals: Ninety (an
EOS scorecard tool), Trainual, OKR tools (Lattice, 15Five), Salesforce quotas, and guidance
on data grids and number inputs (GOV.UK, Adobe React Spectrum, Nielsen Norman Group, Grist).

| What we found | What we did |
|---|---|
| Weekly scorecards are grids: metrics down the side, weeks across, the goal beside each row. People read across a row to see a trend. | The scorecard grid. Our functions have 3–8 metrics each, so they fit on one screen. |
| Monthly and quarterly figures are read-only totals of the weekly numbers. | Only weeks are entered. Months are added up on the Data page. |
| Fast entry means typing a number and pressing Enter or Tab, not opening a form for each value. | Plain number boxes. Enter moves down the column. |
| People skip logging when it's slow or spread over several screens. | One page, and a "Nothing to report" button for quiet weeks. |
| In EOS-style weekly meetings, the leader often types in the whole team's numbers. | The team table. |
| `type="number"` inputs cause trouble: the iPhone keypad has no decimal point, they accept "1e3", and scrolling over them changes the value. | Text boxes with `inputmode="decimal"`, checked by our own rule (`frontend/src/lib/cellInput.ts`). |
| Many tools can't tell "not entered" apart from 0, so missing weeks look like zero activity. About 15% of weeks were missing in the old spreadsheet. | An empty box means "not reported". You type 0 when nothing happened. |

## Decisions

The "D" numbers are used in code comments, so you can search for them.

### Entering numbers

- **D1 Scorecard grid.** Metrics × the 6 weeks up to the current one, plus a "Goal / week"
  column. This replaced an earlier idea of one week at a time with a history table under it.
- **D2 Empty means not reported.** No row is stored for an empty box. Clearing a box deletes
  its row. A 0 has to be typed. "Nothing to report" fills that week's **empty** boxes with 0
  and never overwrites a number already there.
- **D3 How long you can change your own numbers.** Until the end of the month after the month
  the week ends in. For example, the week of 28 Dec – 3 Jan can be changed until 28 Feb. This
  is the same window as SONA. A leader with the grant can correct any week at any time.
- **D5 No future weeks.** A week that starts more than 1 day after the server's date is
  refused. The extra day is there because the server runs on UTC: until about 10–11am on
  Monday in Australia, the server's date is still Sunday. Fixing timezones properly is
  flagged for v1 (spec §4.1).
- **D6 Only weeks inside the membership.** A week that doesn't overlap the membership's
  dates is refused.
- **D7 Only changed boxes are sent.** A save carries only the boxes you touched, and the
  whole save succeeds or fails together. Anything you didn't touch stays as it was.
- **D8 One row per person, metric and week.** A partial unique index in the database
  (`uq_kpi_record_tracked_week`) makes sure of this for numbers typed into the app.
  Imported rows and SONA's monthly rows aren't covered by it. Saves also lock the membership
  rows in ascending id order, so two saves at the same moment can't create duplicates or
  deadlock.
- **D8a Imported and SONA numbers are read only.** If one exists for a box, the box shows it
  as read only ("Imported" or "From SONA") and a save to it is refused.
- **D11a Number limits.** Whole numbers only (Tech Lead, 2026-12-29), within each metric's
  own limits (counts can't go below 0; NPS runs from −100 to 100), and never more than
  9,999,999,999 (the column's size). Only active metrics can be entered.
- **D13 Inactive metrics.** Metrics that come from EXPA or SONA are inactive, so they never
  appear in Tracking. Goals can still be set on them, because EXPA numbers need goals too.
- **Locked weeks say why.** The server sends a reason for each week that can't be
  changed: not started yet, outside the membership's dates, closed (D3), or no
  permission. The grid shows it in a tooltip and reads it to screen readers.
- **Renewals and memberships that just ended** (Tech Lead, 2026-12-29). Renewing for a
  new term creates a second membership (oGV 1 Jun – 30 Nov, then oGV 1 Dec – 31 May). The
  old one's last weeks stay open to the member until the end of the following month (D3).
  My tracking lists every membership of yours that is active, or ended with its last week
  still open, as its own entry, e.g. "oGV (ended 30 Nov)" (`GET /tracking/mine`).
- **D16 Presidents.** An LCP or MCP has no function of their own. If there's nothing for
  them to track, My tracking says so instead of showing an empty grid.

### Who can do what

Permissions come from the permission matrix (`BASELINE_PERMISSION_MATRIX` in
`backend/app/core/permissions.py`), plus the hierarchy rule (spec §3.4): you can only act
for someone ranked strictly below you, and only within your grant's scope.

- **D9 Grants** (data, not code):
  - Members: `kpi_record` `edit` on `own`, limited by the D3 window.
  - `kpi_goal` `create` (team and member goals): team leader `team`, LCVP `lc`, LCP `lc`,
    MC `all`.
  - `function_goal` `create` (function goals): LCVP `function`, LCP `lc`, MC `all`.
- **Each grant counts only for the membership that holds it.** A person can hold several
  memberships at once, for example a Team Leader in oGV who is also a plain Member in BnM. Their
  Team Leader grant reaches their oGV team, not the BnM team, so they can't track their
  fellow BnM Members. The backend's `grant_holders` checks each grant against the
  membership it came from, and the rank check uses that membership's rank. Merging every
  grant into one "widest scope" first gets this wrong. That bug was found twice during
  the build (team table, then Track someone). The browser can only approximate this,
  because `/me` sends permissions already merged (`canTrackTarget`), so the server is
  the real check.
- **D10 Who sets which goal:**
  - **Function goal:** needs a `function_goal` grant that reaches that function in that
    LC. If the metric belongs to particular functions (`function_metric.owner`), only an
    owner function can have a function goal for it. The goal editor shows other rows as
    "Owned by …".
  - **Team goal:** needs a `kpi_goal` grant that reaches the team, from a membership ranked
    team leader or higher. An LCVP can set team goals in any function of their LC; a team
    leader only for their own team.
  - **Member goal:** needs a `kpi_goal` grant that reaches the member, from a membership
    ranked strictly above theirs. Nobody sets their own goals.
- **D10a Who reads goals.** Members see their own goals in their grid. To open a goal sheet
  you need the grant that would let you set it. Without it, the server answers 404.
- **D15 The person search** on Track someone and Set goals reuses the Membership search and
  keeps people the viewer may track. That's an approximation: the server checks again on
  every read and save.

### Goals

- **D11 Goal values.** Goals follow the metric's own limits, so a negative NPS goal is
  allowed. They also have to fit the column (±9,999,999,999.99). A goal of 0 means "no
  goal": the row is deleted, so the next level down applies instead. A goal is stored per
  month. Goals are typed as whole numbers, like tracked numbers. The API still accepts a
  weekly rate for a count (`per: "week"`), stored as the month's goal: × days in the
  month ÷ 7, rounded to a whole number (10 a week in December becomes 44), counts only.
  Set goals no longer sends it: its Per week sets goals for specific weeks instead (D12a).
- **D12 The weekly goal in the grid** is the member's monthly goal for the month the week
  starts in × 7 ÷ days in that month (counts). Averaged and latest-value metrics show the
  monthly goal as it is.
- **D12a Goals for specific weeks** (Tech Lead, 2026-12-29). A goal can be set for one
  week, at function, team or member level (`kpi_week_goal`). It **replaces** the spread-out
  figure for that week only; weeks without one still use the month's goal, and the month
  goal stays what reports compare against (so a month's goal and its week goals can
  disagree, by design). In Set goals, "Per week" shows one month's weeks (a week belongs
  to the month its Monday is in) with ‹ › between months. An empty week box shows the
  month's share as a grey hint; typing a number sets that week; 0 means "no goal this
  week"; emptying it again goes back to the month's figure. Any metric can have a week
  goal, averaged ones too: nothing is added up. This replaces the old "Per week", which
  typed one weekly number and stored it as the month's goal (the API still accepts
  `per: "week"` for older clients). The grid uses a member's own week goal (D12).

### Records

- **D11b Dates.** Every check uses the server's "today", passed down from the endpoint, so
  tests can fix the date. A person's "own" memberships include ended ones: a member whose
  term ended on 30 Nov can still fix November in December, within D3 and D6. A person's team
  is taken as it was during the week, so a team leader can fix last week for someone who has
  since moved team.
- **D14 Audit log.** Each save writes one entry per membership: `kpi_record.save`, with
  `created` / `updated` / `cleared` lists such as `"initial_contact@2026-12-14"`. Goal saves
  write `kpi_goal.save` the same way, with `"<metric>@<month>"`. Entries hold keys and dates
  only, never values or names.

### How the tables look and behave (Tech Lead, 2026-12-29)

All three tables (scorecard grid, team table, goal editor) share these, from the first
round of browser testing:

- **Empty is a dash.** An empty box shows "–" so "not reported" (or "no goal") never looks
  like 0. A legend under each table explains the dash, the people icon ("Entered by a
  leader") and the lock.
- **Locked cells are plain grey text**, not boxes, so it's obvious they can't be typed
  into. A locked week's header shows a lock, "Locked", and the reason.
- **"Nothing to report"** is an outlined secondary button that shows as pressed (with a
  tick) once used, until the next save.
- **Save** stays greyed out until something changes; "Unsaved changes" shows while there
  are any; "Saved." confirms. Leaving the page or changing week asks first.
- **Keys:** Tab moves in reading order; the arrow keys and Enter move between boxes like a
  spreadsheet (Left and Right only once the cursor is at the edge of the number).
- **Layout:** compact rows; the first column stays in view and long metric names wrap, so
  the boxes are never pushed out of sight; no repeated "count" under each metric (the unit
  and description are behind the info button).
- **Contrast:** the Save button keeps black text on AIESEC blue (5.28:1, passes WCAG AA);
  white text would fail (3.98:1).
- **Track someone** lists everyone you may track, ten to a page, with the search on top.

Second round (Tech Lead, 2026-12-29), polish only:

- **Empty boxes** have a lighter edge (`#8F9399`, 3.09:1, the lightest gray that still
  passes WCAG 1.4.11 for a field edge), turning black on hover and focus.
- **This week** is small bold text above the week's dates, not a coloured pill. Every
  header keeps the same slot for it, so all "Nothing to report" buttons line up. That
  button is the theme's outlined button (black text, dark edge), so it reads as clickable.
- **The people icon** ("Entered by your team leader") is pinned to the cell's left edge, so the
  box stays centred.
- **Weekly goals** show as whole numbers, or one decimal below 10 (2.3, not 2.258). A
  number at or above the goal shown beside it gets a faint green tint and a tick, and
  screen readers hear "Meets the weekly goal". It compares with the rounded goal, so
  what you see and the tick agree.
- **The header row stays in view** while scrolling: each table scrolls inside its own box
  (at most 70% of the screen's height), with the header and first column fixed.
- **Metrics are grouped under headings** in the scorecard grid ("Events", "Outreach",
  "Social"...), stored in `attribute.category`, headings A to Z with ungrouped metrics
  last under "Other". When every metric shares one heading (an oGV member's are all
  Outreach) the heading is left out. Set goals doesn't show headings (Tech Lead: not
  needed there), and nor does the team table, where metrics are columns. Editing a heading in the
  Admin console is Phase 2 (post-demo), like editing a description.

## API

| Endpoint | What it does |
|---|---|
| `GET /api/v1/tracking/{membership_id}?end=&weeks=6` | One membership's grid: metrics, weeks (each marked editable or not, with a lock reason), values, weekly goals |
| `PUT /api/v1/tracking/{membership_id}` | Save changed boxes: `{changes: [{week, metric, value \| null}]}` |
| `GET /api/v1/tracking/mine` | Your own memberships for My tracking: active, or ended with their last week still open |
| `GET /api/v1/tracking/teams?lcId=` | Teams you may track (MC must give an LC) |
| `GET /api/v1/tracking/teams/{team_id}?week=` | A team's week: people × metrics |
| `PUT /api/v1/tracking/teams/{team_id}` | Save changed rows. If any row is refused, nothing is saved and the answer names that row's `membershipId` |
| `GET /api/v1/goals/targets?lcId=` | The functions and teams you may set goals for |
| `GET /api/v1/goals?level=&lcId=&functionId=&teamId=&membershipId=&start=&end=` | One target's goals by month (the current term by default), plus `weekGoals` for weeks starting in those months |
| `PUT /api/v1/goals` | Save changed goals: `{target, changes: [{metric, month, value, per}], weekChanges: [{metric, week, value}]}` (`weekChanges` optional) |

Every write goes through a repository function (`backend/app/repositories/tracking.py`,
`reporting.py`), in one transaction, and is written to the audit log. The frontend reaches
all of this through the one `Api` interface (`frontend/src/api/types.ts`). It has an HTTP
version and an in-memory mock (`frontend/src/api/mock/mockTracking.ts`) that follows the same
rules.

## Not built yet (Phase 2)

These are flagged on purpose, not forgotten:

- Colouring boxes green or red against the goal. The Data page will show goal vs actual.
- Reminders for missing weeks.
- A per-function "self-reporting allowed" rule in the matrix (spec §5.2).
- CSV import of tracking (DEV-55).
- A server-side search for "people I can track" (replaces the D15 approximation).
- Making the D3 window an admin setting.
- **"Set below: N"** in the goal editor: the total of goals already set one level down. It
  comes after step 5.1 and reuses that step's level calculation (`monthly_goals`,
  `docs/data-page.md`), which avoids counting team members twice.
- In Set goals, choosing which of a person's roles to set goals for. Today it uses their
  first trackable role.
