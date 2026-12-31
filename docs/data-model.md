# Data model

Explains the tables created by the schema migrations (today a single one,
`backend/migrations/versions/0001_initial_schema.py`), for a reader
with no prior context. See `docs/membership-tool-requirements-spec.md` §4.1
for the source requirements — this doc explains the *implementation*, the
spec explains the *why* at a product level.

**Migration history was squashed on 2026-12-09.** Before any release, the 13
migrations written until then were replaced by one, `0001_initial_schema`, which
builds an identical schema and the same lookup rows (checked with `pg_dump`). The
old files are in git history. New changes are new migrations on top of `0001`.
If a local database ran the old migrations, `make migrate` can't find its revision:
run `docker compose down -v && make bootstrap`.

Every table lives in a SQLAlchemy model under `backend/app/models/`:

| File | Tables |
|---|---|
| `org.py` | `lc`, `term`, `position`, `function` |
| `person.py` | `person` |
| `membership.py` | `membership`, `team`, `team_member` |
| `privacy.py` | `audit_log` (later also `deletion_request`) |
| `attribute.py` | `attribute`, `attribute_value` |
| `kpi.py` | `kpi_record`, `home_chart_default` |
| `user_session.py` | `user_session` |

This grouping isn't enforced by anything — it's a convention matching the
spec's own section breakdown (org-structural lookups vs. the person record
vs. the membership lifecycle). If you add a table, put it in whichever file
groups it with tables it's most related to, and update this doc.

## The tables

### `lc`

One row per AIESEC entity — a Local Committee, or the MC itself (`type =
'MC'`). Both share a table because most of the schema (memberships, teams,
KPIs) applies identically to either; `type` is just a filter. Stored values
are uppercase (`'LC'` / `'MC'`), enforced by a `CHECK` constraint generated
from `LCType` in `app/models/org.py`.

- `name` is unique — two entities can't share a display name.
- `active` is a soft-disable flag. **LCs are never hard-deleted**: "delete"
  in the Admin console means marking the LC inactive, and it can be marked
  active again. Memberships, teams and KPI history keep pointing at an
  inactive LC. Inactive LCs cannot receive new members or be merge targets.
- `state` is the Australian state or territory (`NSW`, `VIC`, …). It is a
  foreign key to `state_timezone`, so only known states can be stored. The
  MC has no state.
- `expa_office_id` is the LC's office id in EXPA, used by the EXPA sync (MVP step
  4). `short_code` is its short name on the national sheet (`USYD`, `UNSW`, `UTS`,
  `MQ`, `MU`, `MON`, `RMIT`, `UWA`, `MUR`), used in tables and CSV files. Both are
  optional (the MC may have neither) and unique, and short codes are uppercase
  (`ck_lc_short_code_upper`). Added in migration `0003`.

#### `state_timezone`

A small lookup: state → IANA timezone (e.g. `NSW` → `Australia/Sydney`).
Config data seeded by its migration, not editable at runtime. Sydney/Melbourne
time (`Australia/Melbourne`) is the default when an LC has no state.

#### How an LC's state reaches `person.timezone`

`person.timezone` always comes from the LC of the person's **most recent
active membership** (latest `start_date`), looked up through `lc.state` →
`state_timezone`. `refresh_person_timezone` (`app/repositories/lc.py`) applies
this rule. It runs when:

- a member is added or transferred (`add_member`),
- an LC's state is changed (everyone currently in that LC is refreshed),
- LCs are merged.

A person with no active membership keeps their last timezone.

#### Merging two LCs

`merge_lcs` merges a **source** LC into a **target** LC as of a merge date
(default today). Nothing in the past is rewritten (spec §5.1), so reports for
any earlier period do not change.

| Record | What happens |
|---|---|
| Membership active at the merge date | Ended the day before the merge date. A new membership (same person, position, function, term, end date) opens in the target from the merge date. |
| Membership that starts after the merge date | Pointed at the target LC. It has no history yet. |
| Membership already ended | Untouched, stays under the source. |
| **KPI records** | Untouched. They stay on the old membership, so they keep counting towards the **source** LC. KPIs logged after the merge go on the new membership and count towards the target. |
| Team in a current or future term | Copied to the target (a target team with the same function, term and name is reused). The source team is left as it was. |
| Team assignment (`team_member`) | Ended the day before the merge date, and a new one opens for the new membership in the target team. |
| Team leader | Carried to the target team if it has no leader. If it already has one, the target's leader is kept and the merge result reports it. |
| Team in a past term | Untouched. |
| Source LC | Marked inactive. |
| `person.timezone` | Refreshed for everyone moved. |

Merging is refused if the LCs are the same, either is inactive or the MC. Each
ended or opened membership and the merge itself are audit-logged.

### `term`

A cycle (e.g. a semester or year) used to time-scope memberships and, later,
KPI data. Just a name and a date range — nothing else references a business
meaning into this table.

AIESEC Australia's terms are `.1` = 1 December – 31 May and `.2` = 1 June – 30
November, named by the year they mostly fall in (December 2025 – May 2026 is 26.1).
**MC terms run 1 August – 31 July** (Tech Lead, 2026-12-10). That pattern is **data in
this table**, not code: nothing computes terms from dates,
so if legislation changes the dates, only the rows change (MVP doc, section 11).

**`level`** is `lc` or `mc` (CHECK `ck_term_level`), or NULL for "any level". It
exists because MC terms overlap LC terms: when a membership is added without a term,
the term covering its start date was picked by date alone, so an LC member added in
September landed in the MC term. Now only terms of the entity's level count (plus
NULL ones). Migration `0005` set the level on existing terms with the standard dates
(1 Dec – 31 May and 1 Jun – 30 Nov: `lc`; 1 Aug – 31 Jul: `mc`); any other term kept
NULL and needs its level set by hand. Choosing a term of
the wrong level is refused ("The chosen term is an MC term. Choose an LC term.").
The rule is `_resolve_term_id` in `app/repositories/membership.py`. Set the level on
every new term.

### `position` / `function`

Lookup tables for "what role" (LCP, LCVP, Team Leader, Member) and "which
function" (BD, MKT, oGV, …) a membership represents. Deliberately plain
lookup tables, not a hardcoded enum in code, so a non-technical admin can add,
rename, or deactivate one at runtime (spec §1.5) without a developer touching
code or writing a migration.

- `key` is the stable, machine-readable identifier code refers to (e.g. when
  checking the permission matrix in a later ticket). It's unique and never
  changes.
- `label` is what's shown in the UI. It can be renamed freely — nothing else
  in the schema references it. Labels are unique ignoring case
  (`uq_position_label_lower`, `uq_function_label_lower`), so "Member" and
  "member" can't both exist.
- `position.rank`: a **higher number is a higher position** (Member = 1 …
  MCP = 7, spec §2). It drives the hierarchy rule (§3.4): you can only act on
  someone whose position ranks below yours, and you can only edit a position
  in the Admin console if it ranks below yours.
- `position.level` (`'lc'` or `'mc'`) says which kind of entity the position
  belongs to (§3.6). `position.can_add_same_rank` is the president exception
  (§3.4): an LCP/MCP may add another holder of the same position. The
  permission code reads both columns, and falls back to the position's key
  only while a column is still empty.
- `active` soft-disables a lookup value without breaking historical rows
  that already reference it (spec §1.5: "renaming or deactivating a lookup
  value must never break historical records that point at it").

Seeded with the spec §2 positions and the agreed functions — see "Seed data" below.

### `chart_group`: which functions' numbers may share a chart

Home and the Data page can draw several metrics on one chart (the Metrics field,
`docs/data-page.md`). Which ones may go together is data, not code (Tech Lead,
2026-12-31):

| `chart_group` | `joins_any` | Functions (`function.chart_group_id`) |
|---|---|---|
| `exchange` | false | oGX, oGV, oGTa, oGTe |
| `partnerships` | false | BD, ER, EwA |
| `marketing` | true | BnM, MaC, MKT, Events, PM, DM |
| *(none)* | | President, MX, FnG, OD |

- Exchange and Partnerships are separate sales funnels: their metrics never share a chart.
- A group with `joins_any` (Marketing) may join either funnel.
- A function with no group (`chart_group_id` null) compares only within itself. So does a
  function added later in the Admin console until someone sets its group.
- Migration `0011_chart_group` creates and fills both. `app/seeds/seed_lookups.py`
  repeats the lists (migrations can't import app code), and `tests/test_chart_group.py`
  checks the copies agree. The seed only fills a group or link that is missing, so a
  change made in the database survives a re-seed.
- To move a function, update `function.chart_group_id` with a migration, and change the
  other two copies to match. There's no Admin screen for this yet (Phase 2).
- The rule itself (one funnel, plus anything that `joins_any`) is in
  `frontend/src/lib/metricChoices.ts`.

### `person`

One row per human. **This is the only table allowed to hold PII** (spec
§4.1) — full name, email addresses, phone number. Every other table refers
to a person only indirectly, through `membership`.

- `aiesec_email` is unique and is the join key used when someone logs in via
  OAuth (spec §9): the verified email from the identity provider is matched
  against this column to resolve who's signed in. With EXPA sign-in,
  it's the **first-sign-in** match. After that the person is
  matched by `expa_id`.
- `status` (`ACTIVE` / `ALUMNUS` / `INACTIVE` / `ANONYMISED`) is a fixed
  lifecycle state, not an admin-editable lookup like `position`/`function` —
  it's structural to how the app behaves (e.g. an `ANONYMISED` person can no
  longer authenticate), so it's a constrained column (enforced by a `CHECK`
  constraint, not just at the Python/ORM level) rather than a lookup table.
- **Deactivating** a person (Admin console → People, DEV-47) sets `status =
  INACTIVE`. It never deletes a row. What it does:
  - An `INACTIVE` person can't sign in. `get_current_person` treats them like an
    `ANONYMISED` one, as "no match" (`docs/auth.md`).
  - Each membership active today ends **yesterday**, so it stops giving access now.
    One that only started today can't end before it began, so it ends today. Their
    `team_member` rows are cut to the same date, and each end is audit-logged.
  - Memberships that haven't started yet are left alone. Being `INACTIVE` already
    blocks the access they'd give, and they don't count as current (see "What current
    member means" under `membership`). A reactivation keeps them.
  - `membership`, `team_member` and `kpi_record` rows all stay, so past totals and
    reports don't change (spec §1.5). `backend/tests/test_admin_people_api.py`
    checks the row counts before and after.

  **Reactivate** sets the status back to `ACTIVE` and doesn't restore ended
  memberships: they are history, so the admin assigns a new one. The main app's
  Add member refuses an `INACTIVE` person ("Contact your MC"), so only Reactivate
  can undo a deactivation. Reactivate always sets `ACTIVE`, even for a former
  `ALUMNUS`; the admin changes it back by hand if that matters.
- `anonymised_at` is set when a deletion request results in anonymisation
  (spec §8.2). The actual deletion-request workflow is a separate ticket;
  this column exists now because it's part of the `person` table's shape per
  spec §4.1.

#### EXPA identity

`person.expa_id` is a nullable,
unique string containing the person's stable EXPA identifier.

At first successful EXPA sign-in, the backend matches the verified
AIESEC email to an unlinked local person with an active membership.
It then stores the EXPA ID.

Subsequent sign-ins match by EXPA ID first, rather than relying
on email remaining unchanged.

Anonymised people cannot authenticate. The anonymisation workflow
must clear `expa_id` when implemented. Until then, the manual procedure in
`docs/admin-guide/06-deletion-requests.md` clears it and revokes the person's sessions.

### `user_session`

Added for EXPA sign-in (DEV-82).

Stores pending OAuth attempts and authenticated server-side sessions.

| Column | Purpose |
|---|---|
| `id` | Internal primary key |
| `token_hash` | Unique SHA-256 hash of the session cookie token |
| `person_id` | Nullable FK to `person`; null during pending OAuth |
| `oauth_state_hash` | Nullable unique SHA-256 hash of OAuth state |
| `created_at` | Session creation time |
| `expires_at` | Absolute expiration time |
| `revoked_at` | Nullable revocation timestamp |

Raw session tokens and OAuth state values are never stored.

A successful OAuth callback rotates the pending session token,
links the authenticated person, and establishes a fixed 12-hour
session by default.

Logout revokes the session. Expired or revoked sessions are rejected.

### `membership`

The record of a person's assignment to an LC, in a position (and usually a
function), for a term. This is the table every other feature — access
control, KPI attribution, reporting — ultimately joins through.

**A `membership` row is never edited to reflect a change.** If someone
changes position, changes function, moves LC, or leaves:

1. The old `membership` row gets an `end_date`.
2. A new `membership` row is inserted for the new assignment.

History is the point — spec §5.1 is explicit that this is "no in-place
mutation." This is also why there's no `is_current` boolean column: a stored
flag could drift out of sync with reality if someone forgot to flip it.
Instead, "is this membership current" is answered by a query:

```sql
start_date <= :as_of AND (end_date IS NULL OR end_date >= :as_of)
```

**The one exception is a correction.** The Admin console's Memberships screen can
*correct* a membership's position, function or dates in place (spec §2A.2,
`repositories/admin_people.py::correct_membership`). That is only for fixing a
data-entry mistake, so the row shows what should have been recorded. The audit
entry (`membership.correct`) keeps the before and after of each changed field, so
the original is still on record. A real change of role still uses end + insert. The
LC can't be corrected: moving someone to another LC is a transfer. A function can't
be corrected once the membership has been in a team, because the team belongs to
the old function. End it and assign a new one instead.

"Is it current" is implemented in
`backend/app/repositories/membership.py::get_active_memberships_for_person`.
A person can have **more than one** concurrent `membership` row (e.g. Team
Leader in one function, ordinary Member in another) — the repository
function returns all of them.

#### What "current member" means

A membership counts as current on a day when **both** are true:

1. its dates cover the day (`start_date <= day` and `end_date` is empty or not before the day), and
2. the person's `status` is not in `SIGN_IN_BLOCKED` (`INACTIVE` and `ANONYMISED`).

So an `ALUMNUS` with a running membership still counts, while an `INACTIVE` or
`ANONYMISED` person never does. The second part exists because deactivating someone
keeps their future memberships (so a reactivation restores them): without it, such a
membership would start counting on its start date. Use the helper
`is_current_membership(ref_date)` in `repositories/membership.py` for every "current
member" query. Don't write the date check by hand.

#### Overlaps and upcoming memberships in another LC

`membership_conflict` (`repositories/membership.py`) runs before any new membership is
written, from both the Admin console's Assign and the main app's Add member. Besides the
MC/LC and same-function overlap rules, it **refuses a new membership when the person has
a membership in another LC that hasn't started yet**. A transfer ends the old
memberships the day before the new one starts, which would otherwise mean cancelling one
that never began. The Admin console's message names the LC and the start date. Add member
gets a vaguer one ("…coming up elsewhere. Contact your MC."), because an LC-scoped user
mustn't learn about another LC's records.

- `function_id` is nullable because some positions (e.g. LCP) aren't tied to
  one function. **Presidents (LCP, MCP) have no function** (Tech Lead,
  2026-12-24): `function_for_position` in `app/core/permissions.py` stores null for
  them on Add member, Assign and Correct, accepts the old key `president` and drops
  it, and refuses `president` for anyone else. The `president` row in `function`
  stays as a lookup row (Settings lists it; `hr_size` links to it, which SONA task
  6.3 should settle).
- `is_primary` flags which concurrent membership is a person's "main" one,
  for anywhere the UI needs to pick just one (e.g. a default landing
  dashboard). Not used for access control — per spec §3.2, access is the
  union across *all* active memberships.

### `team`

A team within one function within one LC, for one term. `leader_membership_id`
points at the `membership` row of whoever leads it (nullable — a team can
exist before a leader is assigned). Adding a Team Leader to a team with no leader
makes them its leader (`add_member`, audited as `team.set_leader`; Tech Lead,
2026-12-24). A team that already names a leader keeps them.

### `team_member`

Join table between `membership` and `team`. Time-scoped the same way as
`membership` (`start_date`/`end_date`, no in-place mutation) so team history
is preserved the same way membership history is.

**A `team_member` row stays inside its membership's dates.** (Rows that started before
a new end date are cut to it. A row that starts after it is closed on its own start day.)

- When a membership ends earlier (end, deactivate, transfer), `end_team_rows` cuts team
  rows that would outlast it to the new end date. A row that starts *after* the new end
  date is ended on its own start date, so it becomes the shortest possible row. Nothing
  is deleted.
- When a correction moves a membership's start date later, team rows that start earlier
  are moved forward to the new start. If a team row would then end before it starts, the
  correction is refused.

### `audit_log`

One row
per privacy/config action or sign-in (spec §8.4): who acted
(`actor_membership_id`, or `actor_person_id` for sign-ins, which happen
before a membership is chosen; both null for `system`), what they did
(`action`, e.g. `kpi_record.edit`), to what (`resource_type`, `resource_id`),
a one-line `summary`, an optional JSON `diff` of before/after, and
`created_at`.

**Writing to it.** Always call `app.core.audit.record_audit(session, ...)`.
It adds the entry to the caller's session without committing, so the entry
is saved if and only if the change it describes is saved. `diff` must never
contain personal data. Entries can't be edited or deleted, so a leak there
is permanent.

**No foreign keys on the actor columns.** Spec §8.3 says that when a person
is hard-deleted, the log is kept and its actor ids are left dangling on
purpose. A foreign key would either block that delete, or (with
`ON DELETE SET NULL`) try to update `audit_log`, which the database rejects
(see below).

**Append-only, enforced by the database.** The migration installs two
triggers that call `audit_log_block_mutation()`, a function that only ever
raises an error:

- `audit_log_no_update_or_delete`: `BEFORE UPDATE OR DELETE`, per row.
- `audit_log_no_truncate`: `BEFORE TRUNCATE`, per statement. Row-level
  triggers don't fire on `TRUNCATE`, so without this one the whole log could
  be emptied without any error.

Both triggers are set to `ENABLE ALWAYS`. Without that, a session could run
`SET session_replication_role = replica`, which normally switches triggers
off, and then edit the log with no schema change at all.

`INSERT` and `SELECT` are unaffected. `backend/tests/test_audit_log.py`
attempts each blocked statement with raw SQL and asserts it's rejected.

**Two layers: triggers and grants.** The triggers fire for every user, including the tables'
owner and a superuser, which is what local Docker and CI connect as. Grants alone would do
nothing there. On a deployment the app connects as a limited user that also has no right to
change this table (migration `0012`, see "Database roles" below). Losing one layer doesn't
open the log.

**What it doesn't stop.** The user that owns the tables (the migrator) can still drop the
triggers or the table. That can't happen by accident: it takes a deliberate schema change,
through a migration and code review. The app's own user can't do it.

## Database roles

On a deployment, the app doesn't own its tables, so a bug or a break-in can't change the
schema or rewrite the audit log.

| Role | Signs in | What it can do |
|---|---|---|
| `membership_tool_migrator_dev`, `_prod` | the migration job | Owns the tables. The only one that can create or change them |
| `membership_tool_app_dev`, `_prod` | the running app | Only what it gets from `membership_tool_runtime` |
| `membership_tool_runtime` | nobody | Holds the app's rights: read and write rows in every table, except: only add to and read `audit_log`, and only read `alembic_version` (which migrations have run) |

- **Why a shared role?** Migrations grant rights to `membership_tool_runtime` and never name
  an environment, so the same migration works on dev and prod.
- **New tables are covered automatically** (`ALTER DEFAULT PRIVILEGES` in `0012`), as long as
  the migrator creates them.
- **dev and prod share one database server.** Each user can only connect to its own
  environment's database.
- **Locally and in CI** one superuser does everything, so these limits don't apply.
  `backend/tests/test_runtime_role.py` switches to the runtime role to test them.

How migrations run: [`database-changes.md`](database-changes.md).

## EAV: `attribute` + `attribute_value`

Everything else in this schema so far is an ordinary relational table: fixed columns,
real foreign keys, one migration per shape change. `attribute` / `attribute_value`
deliberately break that pattern — this is the **only** EAV (entity–attribute–value)
part of the schema, and it's worth being explicit about why.

**Why EAV, and why only here.** Custom person/membership fields (e.g. shirt size,
dietary requirements) and KPI definitions are the one part of this domain that
genuinely changes term-to-term, in ways nobody can predict in advance (spec §4). A
new function might introduce a new metric mid-term; a new committee might want a new
custom field. Spec §1.5 requires that adding one of these be a runtime admin action —
insert a row — never a migration. A fixed-column table can't do that: adding a field
would mean `ALTER TABLE` plus a code change, exactly what the turnover constraint says
to avoid. EAV trades that flexibility for weaker guarantees (see "What's given up"
below), which is why it's reserved for genuinely volatile data. Every other table
(`lc`, `person`, `membership`, `team`, …) is structural — it doesn't change shape
term-to-term — so it stays a plain table with real columns and constraints, which are
easier to read, query, and reason about for a new developer.

**`attribute`** — the catalog. One row per custom field *or* per KPI definition
(`applies_to = 'kpi'`); adding either is an insert here, not a migration. `data_type`
says which single typed column on `attribute_value` (or, for a KPI attribute,
`kpi_record.value_number` — see below) a value gets written to. `validation` is a
small JSON contract applied on write by `app/repositories/attribute.py`, not a DB
constraint — the shape of "valid" depends on `data_type`, which varies per row, so no
single CHECK constraint on the values table could express it:

| Key | Applies to | Meaning |
|---|---|---|
| `required` | any | value must not be `None` |
| `min` / `max` | `number`, `date` | inclusive bound (a `date` bound is an ISO string, e.g. `"2026-01-01"`, since JSON has no date type) |
| `regex` | `text` | value must fully match |

`enum`-typed attributes are validated against `attribute.enum_options` instead (not
`validation`) and stored as their option string in `value_text`.

`function_id` scopes an attribute to one function (null = every function).
`term_introduced_id` is provenance only (which `term` this was first tracked in) — it
is an FK to `term` rather than a free-text field, to stay consistent with every other
term-scoping column in the schema, and it never gates reads or writes.

**`attribute_value`** — one row per `(attribute, entity)` for `applies_to IN
('person', 'membership')`. `entity_id` is a **polymorphic reference**: it means a
`person.id` or a `membership.id` depending on `entity_type`, and a single column
cannot be a real foreign key to two different tables. This is the concrete cost of
using EAV here — the database cannot enforce that `entity_id` actually points at an
existing row, unlike every FK elsewhere in this schema. `app/repositories/attribute.py`
is the only place that should write an `attribute_value` row precisely because of
this: it's where that missing guarantee is compensated for (the application always
has a real `Person`/`Membership` object in hand before calling it, never a bare id
typed in from elsewhere).

The unique constraint on `(entity_type, entity_id, attribute_id)` enforces that every
attribute here is single-valued — setting a value for an entity that already has one
overwrites it (`set_attribute_value`'s upsert), it never inserts a second row. That
column order also makes the same index serve "every attribute value for this person"
lookups, not just the uniqueness check.

**What's given up, concretely, versus a normal table:** no DB-level referential
integrity on `entity_id`; no per-attribute DB type constraint (a bug in
`app/repositories/attribute.py` could in principle write a mismatched column, whereas
a real column's type is enforced by Postgres itself); reporting queries over custom
fields need an extra join through `attribute` to know which typed column to read,
rather than referencing a plain column by name. This is the deliberate trade for not
needing a migration every time a new field or metric appears — acceptable because
`attribute_value` rows are individually small and low-volume compared to `membership`
or `kpi_record`, and because the single write path keeps the missing guarantees to a
short, testable list rather than scattering `INSERT`s across the codebase.

### Editing the catalog

Admins add, edit and retire KPIs and custom fields in the Admin console's
**Metrics & custom fields** screen (spec §1.5), backed by `GET/POST/PATCH
/api/v1/attributes` (`app/api/v1/attributes.py`). Every call needs `manage` on
`attribute`, which `app/core/permissions.py` grants to the MC and admin positions
at `all` scope (so at least two people always hold it). Every create, edit,
deactivate and reactivate writes an `attribute.*` audit entry with a before/after
diff of the changed fields; an edit that changes nothing writes nothing.

Because stored values depend on the catalog row, an edit can't change everything.
The rules live in `app/repositories/attribute.py` (`create_attribute`,
`update_attribute`, `deactivate_attribute`):

| Field | Rule | Why |
|---|---|---|
| `key` | Set once, lowercase `a-z 0-9 _`, unique. | Code and reports refer to it. |
| `applies_to` | Set once. | It decides which table holds the values. |
| `data_type` | Locked once any `attribute_value` or `kpi_record` references the row. A KPI must be `number`. | Values sit in the typed column `data_type` picks; `kpi_record` only has `value_number`. |
| `enum_options` | Options can be added; one still held by a stored value can't be removed. | A stored choice would point at nothing. |
| `validation` | Checked on save: only the rules that fit the data type (`required` always, `min`/`max` on number and date, `regex` on text), `min <= max`, a regex that compiles. | A bad rule should fail when an admin saves it, not later when someone records a value. Changed rules apply to new writes only. |
| `label`, `unit`, `function_id` | Freely editable. | Display and scoping only. |
| `description` | Set by the metric seed; not editable in the Admin console yet (post-demo). | "What counts", shown to whoever records the metric (migration `0004`). |
| `category` | Set by the metric seed (`CATEGORIES` in `app/seeds/seed_metrics.py`); not editable in the Admin console yet (post-demo). Null = no heading. | The heading the Tracking grid groups the metric under, e.g. "Events" or "Outreach" (migration `0007`, which also filled it in on databases seeded earlier, never overwriting a value already set). |

**Retiring (`active = false`)** is the only "delete" — there is no delete endpoint.
A retired attribute keeps every value already recorded against it, and those values
still count in rollups (`rollup_by_function` doesn't look at `active`). It just takes no
new values: `validate_and_coerce` (shared by `set_attribute_value` and `record_kpi`)
rejects writes to it. Reactivating undoes this. To change a locked `data_type`, retire
the attribute and add a new one with a new `key`.

A retired KPI takes no new `kpi_record` rows, **imports included**. To backfill history
for one, reactivate it, import, then retire it again. Each step is audit-logged.

A retired attribute's stored value can still be **cleared** (set to null), so deletion
requests (spec §8) work on retired fields. `required` stops applying once retired.

A KPI that is a function's **homepage default** (`home_chart_default`) can't be retired
or moved to another function until that default is changed. Moving it to the same
function or making it shared (`function_id` null) is fine, because the default still
works (docs/home-chart.md).

### Editing your own custom fields (Profile, spec §2A.9)

Everyone can edit their own **person-level** custom fields on the Profile page,
through `GET` and `PATCH /api/v1/me/custom-fields` (`backend/app/api/v1/me.py`, logic
in `backend/app/repositories/person.py`). They are separate from `GET /api/v1/me`
(the sign-in check, `auth.py`) so a problem with the attribute catalog can never stop
anyone signing in. Profile's position history has its own route for the same reason,
`GET /api/v1/me/memberships` (`membership_history` in `person.py`): every membership
the person has held, past, current and future, newest first. `/me` itself lists only
**active** memberships, because only those grant access (§3.2); the history is for
display and grants nothing. The decisions, and why:

- **Only your own record.** The endpoint takes no person id. The person is always
  the signed-in actor, so there is no input that could point it at someone else.
  The rank check (§3.4) doesn't apply, because you are always acting on yourself.
  The endpoint still checks `member_record:edit` in the permission matrix, so the
  rule stays data, not code.
- **Locked fields are rejected, not ignored.** The body is `{attribute_key: value}`.
  Only keys of active `attribute` rows with `applies_to = 'person'` (and, for a
  function-scoped attribute, only if you're currently in that function) are
  accepted. Anything else, such as `full_name`, `aiesec_email`, membership fields,
  dates or another person's id, gets a 422 and **nothing** is saved. Name, email,
  membership and dates are changed by an admin (§2A.2).
- **All or nothing.** Every field is validated before any is written, and the
  values and the audit entry share one transaction.
- **Unchanged values aren't rewritten**, so `recorded_at` keeps meaning "last
  changed", and saving without changes writes no audit entry.
- **The audit entry lists which keys changed, never their values.** Custom
  fields (dietary needs, shirt size) are personal data, and `audit_log` can never
  be edited or deleted (§8.4), so a value written there could never be removed,
  even by a deletion request. The entry is `action = 'person.edit'`,
  `diff = {"changed_keys": [...]}`.
- **`recorded_by`** is the person's acting membership (their highest-ranked
  active one, as chosen in `app/api/deps.py`). A person with no active membership
  can't edit (403). They see the not-allocated page anyway.

## `kpi_record`

KPIs are catalogued in `attribute` like any other volatile field (`applies_to =
'kpi'`), but their **values** live in their own table, not `attribute_value`. A KPI is
recorded once per member *per reporting period* — many rows over time for the same
`(attribute, member)` pair — which doesn't fit `attribute_value`'s one-row-per-entity,
uniqueness-enforced shape at all. `kpi_record` is an ordinary time-series table, not
EAV, aside from `attribute_id` naming which metric.

**Grain rule: one row per member per KPI per reporting period** (or per discrete
event, for functions that track events rather than periods). This is a convention
enforced by `app/repositories/kpi.py::record_kpi` being the only write path, not a DB
constraint — a hard uniqueness constraint on `(attribute_id, membership_id,
period_start, period_end)` would incorrectly block a function logging more than one
event-based record in the same window. **Never store a pre-summed total**: every
LC/function/team/date-range rollup is computed at query time
(`app/repositories/kpi.py::rollup_by_function`, `app/repositories/analytics.py`), never a maintained
aggregate. How records combine depends on the KPI's `aggregation` (below).

**Tracking's weekly rows are unique** (migration `0006`, MVP step 3). Numbers entered
on the Tracking page (`source` `self` or `leader`) cover one Monday-to-Sunday week, and
the partial unique index `uq_kpi_record_tracked_week` on `(membership_id,
attribute_id, period_start, period_end) WHERE source IN ('SELF', 'LEADER') AND
period_end = period_start + 6` allows one such row per membership, metric and week.
(The enum is stored by name, hence the capitals.) Imports, SONA's monthly numbers
(`system`) and event-based rows of other lengths are outside the index, so they keep
their own grain. The write path for Tracking is
`app/repositories/tracking.py::save_cells`, which inserts through `record_kpi`:

- **A blank cell has no row.** "Not reported" and 0 are different: clearing a cell
  deletes its row, and a 0 is stored like any other value.
- **Saving again updates the row** (value, `source`, `recorded_by`, `recorded_at`).
  Two saves at once can't both insert: the endpoint locks the membership rows first
  (`lock_memberships`, ascending id), and the index is the backstop.
- A cell holding an `import` or `system` row is read-only in Tracking.
- The time limits and permissions are in `docs/design/tracking-and-goals.md`.

- `attribute_id` must reference an `attribute` row with `applies_to = 'kpi'`. A plain
  FK can't express that condition (it can only say "some row in `attribute` exists"),
  so `record_kpi` checks it explicitly on every write instead.
- `membership_id` is the only person/org link this table needs — it gives the
  contributor's person, LC, function, and term transitively through `membership`, so
  none of those are duplicated here.
- `team_id` is a **deliberate denormalisation** for fast team rollups (spec §4.3): the
  team the member belonged to *as of `period_start`*, resolved once by `record_kpi`
  and never rewritten afterwards. A later team move does not update past
  `kpi_record` rows — this matches the append-only history convention `membership` /
  `team_member` already use, and means a team's historical KPI rollup reflects who was
  actually on it at the time, not who's on it now.
- Rollup queries (`rollup_by_function`) use **overlap** semantics against the requested
  date range (`period_start <= :range_end AND period_end >= :range_start`), not
  "fully contained in the range" — a dashboard's arbitrary custom range (spec §6)
  won't usually line up exactly with recorded periods, and excluding a record just
  because it straddles the range boundary would silently under-report.

### `attribute.aggregation`: how a KPI's values combine

Added in migration `0002` (MVP task 1.2). When several records become one number
(several weeks, several members), the KPI says how:

| Value | Rollup | Use it for | Example |
|---|---|---|---|
| `SUM` (default) | adds them up | counts | `initial_contact`, meetings |
| `AVERAGE` | their mean | scores, durations | Event NPS, process time |
| `LATEST` | the value with the latest `period_end` (ties: latest `recorded_at`, then highest `id`) | balances, sizes | cash at bank, HR size |

Both rollups call `app/repositories/kpi.py::aggregate_values`. This fixes the old
national sheet's year-to-date column, which summed NPS and cash at bank. Existing KPIs
became `SUM`, which is what every rollup did before. The stored records never change:
switching a KPI's aggregation only changes how they're combined when shown. It isn't
editable in the Admin console yet (post-demo); the metric seed (task 1.6) sets it.

### `attribute.lower_is_better`: when a smaller number is better

Added in migration `0010` (MVP step 5). True for the EXPA process times
(`expa_<product>_pt_*`) and the broken counts (`expa_<product>_approval_broken`,
`…_realisation_broken`); false for everything else. GvA is still Actual ÷ Goal, as in
the old sheet; the Data page leaves these metrics out of the Productivity Score (`docs/data-page.md`, which also explains how goals and
actuals are combined for any date range and level). Seeded,
like `aggregation`, and not editable in the Admin console yet. The migration flags the
metrics an existing database already has, because the seed only inserts.

### `function_metric`: which functions use a KPI

Added in migration `0002` (MVP task 1.2). One row per (function, KPI) pair; primary
key `(function_id, attribute_id)`; no cascades. It lets one KPI belong to several
functions: `initial_contact` to every exchange function, and `accounts_engaged` to
every marketing naming variant (BnM, MaC, DM, MKT; see spec §2).

**The rule for "can function F use KPI M"**, in
`app/repositories/kpi.py::metric_available_to` and nowhere else:

1. M has rows in `function_metric` → only the linked functions.
2. M has none → the older single `attribute.function_id`: NULL means every function.
   Kept so KPIs created before this table keep working.
3. A membership with **no function** (a president) → only KPIs with no links and
   `function_id` NULL. (Open for SONA, task 6.3: LC-level numbers recorded by an LCP.)

It's used by `record_kpi` (a member can only record KPIs their function uses), the
homepage chart's KPI list and default, and `metrics_for_function`. The write path is
`set_metric_functions`. It isn't editable in the Admin console yet (post-demo).

**Owners (`owner`, migration `0004`, MVP task 1.6).** Some numbers are produced by
one role and only looked at by others. Marketing produces EOIs (expressions of
interest), which oGX also watches. Exchange produces OPENs onward, which marketing
also watches. MC's goal sheet lists such a number under both portfolios (oGV
"# OPENs" and BnM "# GV Opens"), but only the producing role's goal should count.

- `owner = true` marks the links of the owning role. LCs name roles differently, so
  it's flagged on **every naming variant** of the role: bnm, mac, mkt, events, pm and
  dm own EOIs; ogx and ogv own OPENs onward (oGX overarches the products). In an LC,
  the owner is whichever variant it has.
- Only numbers one role produces and others reference have owners: the EXPA numbers.
  Shared lead measures (`ec_sat` for every exchange function, the marketing
  metrics) have none, because each function tracks its own members' work and sets
  its own goals for it.
- Ownership affects **goals only**. The goal import (task 1.8) loads the owner's
  sheet row and warns if another portfolio's row disagrees. The goals API (task 3.4)
  lets only an owner set a function-level goal. Everyone linked still sees the
  number.
- Write it with `set_metric_functions(..., owner_ids=...)` (owners must be linked),
  read it with `metric_owners(attribute_id)`.

**The funnel's names:** EOI (expression of interest, formerly "sign-up") → OPEN →
applied → accepted → approved → realised → finished → completed. The sheet's
"SU→OPEN %" is EOI→OPEN % here.

**Indexes (spec §10):** `kpi_record(attribute_id, membership_id, period_start)` for a
date-range rollup of one KPI scoped to a member, and `membership(lc_id, function_id,
start_date, end_date)` for resolving a scope's active memberships — both added in the
`kpi_record` migration, since `kpi_record` is what starts actually querying
`membership` that way.

## Weeks (no table)

**Weeks run Monday to Sunday** (Tech Lead decision, 2026-12-10). They're calculated in
`app/core/weeks.py`, so there is **no calendar table** and nothing to add each year:

- `week_of(day)` gives the week containing any date: the one starting on the Monday on or
  before it. A Sunday belongs to the week it ends.
- `weeks_between(start, end)` gives every week overlapping a range, in order.
- `Week.label` ("7–13 Dec 2026", "28 Dec 2026 – 3 Jan 2027"), and `next()` / `previous()`
  for the week view, which scrolls week by week.

Tracking stores a week as a `kpi_record` with `period_start` = Monday and `period_end` =
Sunday.

**A week can cross a month, a term or a year.** Monthly figures split it by days:

| Aggregation | How a crossing week counts in a month |
|---|---|
| `sum` | The value × (days of the week in that month ÷ 7). Mon 28 Dec – Sun 3 Jan with 14 chats: 8 to December, 6 to January |
| `average` | Weighted by those days |
| `latest` | The latest week that touches the month |

That rule belongs to the rollup queries (MVP tasks 5.1 and 7.1).

**History.** The first version (migration `0003` as drafted 2026-12-09, never committed)
had a `reporting_week` table copying the national sheet's month-bound calendar ("Jan W1"
= 1–11 January). It was replaced because it needed MC to supply every year's weeks, and
those weeks follow no fixed rule. Weekly numbers therefore won't line up with the old
sheet's; the tool replaces the sheet.

## `kpi_goal`

Goals, the "G" in goal vs actual (migration `0003`, MVP task 1.4, MVP doc section
11). **Grain: one goal per level, metric and month.**

| Column | Purpose |
|---|---|
| `lc_id` | → `lc`. Every goal belongs to an LC |
| `function_id`, `team_id`, `membership_id` | The level. None set = an **LC** goal; exactly one set = a **function**, **team** or **member** goal. CHECK `ck_kpi_goal_one_level` |
| `attribute_id` | → `attribute`, the metric (a KPI) |
| `month` | Always the 1st of the month (CHECK `ck_kpi_goal_first_of_month`) |
| `value` | The goal for that month |

- **Unique** on all six level/metric/month columns with **NULLS NOT DISTINCT**
  (Postgres 15+). Without it, Postgres treats every NULL as different, and two
  LC-level goals for the same metric and month would both be allowed.
- **Weekly goals are stored monthly.** A "10 a week" goal is converted when it's
  entered: × (days in the month ÷ 7), for `sum` metrics only.
- **No sign CHECK on `value`** on purpose: NPS goals can be negative.
- **Part months are prorated by days** when goals are compared with a date range,
  and the **level rule** (a goal set at the view's level, else the sum one level down,
  else none) is applied there too. Both belong to the goal-vs-actual query (task
  5.1). `goals_for` only returns the monthly rows, at every level.
- `app/repositories/reporting.py::set_goal` is the write path. It stores the 1st of
  the month and makes the checks an FK can't: the metric is a KPI, at most one level
  is given, the function (or the team's or member's function) can use the metric, a
  team or member belongs to `lc_id`, **a member goal's month overlaps the membership**
  (a NULL `end_date` means still running), and the value is in range: the metric's
  own `validation` min/max (counts from 0, NPS from −100 to 100) and at most
  ±9,999,999,999.99, what `Numeric(12, 2)` holds. It doesn't require the metric to be
  active, because EXPA and SONA numbers are inactive in Tracking but still have goals.
  It is **one atomic statement** (`INSERT … ON CONFLICT DO UPDATE` on
  `uq_kpi_goal_level_metric_month`), so two saves at the same moment can't both
  insert. No audit entry or permission check: the goal import (1.8) and the demo seed
  (1.7) call it directly.
- **Goals set in the app** go through `save_goals` (MVP task 3.4), which adds who may
  set what (`can_set_goal`, `docs/design/tracking-and-goals.md`), the owner rule for
  function goals, weekly input (× days in the month ÷ 7, `sum` metrics only), and one
  `kpi_goal.save` audit entry with metric keys and months only. **A goal of 0 is
  removed** (`clear_goal`), as the import treats 0 as "no goal", so the level rule
  falls through to the level below.
- **Indexes on the foreign keys** `function_id`, `team_id`, `membership_id` and
  `attribute_id` (migration `0006`). `lc_id` leads the unique constraint.
- No cascades.

### `kpi_week_goal`: a goal for one specific week

A week's goal is normally its month's goal spread over the month (× 7 ÷ days in the
month, counts only). `kpi_week_goal` (migration `0008`, Tech Lead 2026-12-29) holds a goal
set for **one specific week**, which replaces that figure for that week only: a busy
campaign week can ask for more, an exam week for none. Monthly goals, and so every report
and rollup, are unchanged; they read `kpi_goal`.

| Column | Meaning |
|---|---|
| `lc_id`, `function_id`, `team_id`, `membership_id` | The level, as in `kpi_goal`, except exactly one of function, team or member is set (CHECK `ck_kpi_week_goal_one_level`): week goals are set in the app, never imported |
| `attribute_id` | The metric |
| `week_start` | The week's Monday (CHECK `ck_kpi_week_goal_monday`). A week belongs to the month its Monday is in |
| `value` | The goal. **0 is stored** and means "no goal this week"; clearing the box deletes the row, so the week goes back to the month's figure |

- One goal per level, metric and week (`uq_kpi_week_goal_level_metric_week`, NULLS NOT
  DISTINCT), written by `set_week_goal` with one atomic upsert.
- `set_week_goal` runs the same checks as `set_goal` (KPI, the level's function uses the
  metric, same LC, the value's range), plus: a Monday, and a member's week overlaps the
  membership. `save_goals` adds the permission check and the owner rule, as for months;
  the audit entry names `key@week YYYY-MM-DD`.
- Read by the goal sheet (`weekGoals`) and by the tracking grid, which uses a member's
  own week goal where there is one (`app/repositories/tracking.py::_weekly_goals`).
- Indexes on the four foreign keys; no cascades.

**Goals for EXPA and SONA numbers.** MC's goal sheet has goals for EOIs, oGV opens
through completes, process times, revenue and contracts. The metric catalog (task
1.6, `seed_metrics.py`) seeds them as inactive `attribute` rows, so goals can point at
them. Where two portfolios list the same number, only the owning role's goal counts
(`function_metric.owner`, above).

**Per product (MVP step 4, Tech Lead 2026-12-29).** EXPA splits its funnel by product, so
oGV, oGTa and oGTe each have their own stage and process-time metrics
(`expa_<function>_<stage>`), owned by that function, and oGX (an LC with no separate oGT
VPs) has `expa_ogx_*`: all products combined. Opens (`expa_ogv_open`, relabelled
"Opens"; the key predates the split) and EOIs are one number for all products, linked to
every exchange function. Migration `0009` removed oGX's links to the GV-only metrics on
existing databases; `make seed` adds the new ones. Which stored EXPA cells each reads:
`docs/exchange-data.md`.

### Importing MC's goals (`make import-goals`, MVP task 1.8)

MC sets every LC's monthly goals in a Google Sheet. `make import-goals year=2026`
reads a CSV export of its "LC Goals" tab (`backend/app/seeds/goals.local.csv`,
git-ignored and kept out of images: it is real MC data) and saves **LC-level** goals
(no function, team or member) through `set_goal`. Code: `app/seeds/goal_sheet.py`
(reading, no database) and `app/seeds/import_goals.py` (saving). How to run it:
`docs/local-development.md`, "Loading MC's goals".

- **Layout.** Row "PORTFOLIO, METRIC" is the header. Above it, each LC's short code
  starts a 13-column block: an empty column, then JAN to DEC. The months have no year,
  so the command is told which. If the layout changes, the import stops and names the
  column. It never shifts goals into another month.
- **The name map** (`app/seeds/goal_sheet_names.csv`, committed: labels and keys only)
  says which metric each sheet row is: `portfolio, sheet_metric, function_key,
  metric_key`. Matching ignores case and extra spaces, nothing else. An empty
  `metric_key` means "known, not imported on purpose" (percentages, per-member ratios,
  MX and finance rows we have no metric for yet). A row not in the map is listed as
  "Not recognised", never guessed. When MC adds a row, add a line to the map.
- **The map is checked first.** An unknown function or metric, a metric the portfolio
  can't use, or two rows that would both load one metric stops the import before
  anything is written.
- **Only the owner's row is loaded.** For an owned metric (oGV "# OPENs" and BnM
  "# GV Opens" are both `expa_ogv_open`), the other row is compared month by month.
  The report lists months where the two differ, and months where only the other row
  has a goal (nothing is loaded for those), for MC to fix.
- **0 means no goal.** The sheet is pre-filled with zeros. Empty cells, `-`, `$ -`
  (however it's padded) and tick boxes are also "no goal". Anything else that isn't a
  number (`abc`, `70%`) is reported with its LC and month, and any goal already saved
  for that month is kept; the rest still loads.
- **The sheet is the source of truth for that year's LC goals.** Importing again
  replaces changed values and removes, for the LCs in the sheet, the year's LC goals
  whose cell is now empty or whose row is gone (deleted, renamed, or no longer
  imported by the map). LCs missing from the sheet, other years, and function, team
  and member goals (set in the app) are never touched. Try `--dry-run` first: the
  report shows how many goals would be removed.
- An LC code the database doesn't have (the sheet has MUR) is reported and skipped.
  LCs are matched by `lc.short_code`, which is unique. A sheet with no LC codes, or
  a `--year` outside 2000–2100, is refused.
- One audit entry per import (`goal.import`), with counts per LC. The printed report
  has counts and labels only, never goal values.

## EXPA's exchange numbers: `expa_count` and `expa_monthly`

A copy of EXPA's outgoing exchange numbers, written by `make expa-sync` (migration
`0009`, MVP step 4). **Counts and days only**, no personal data. How the sync works and
which metric reads what: `docs/exchange-data.md`. What EXPA returns: `docs/expa-api.md`.

### `expa_count`: the weekly funnel

| Column | Meaning |
|---|---|
| `lc_id` | → `lc`. The MC's row holds EXPA's national total |
| `week_start` | The week's Monday (CHECK `ck_expa_count_monday`) |
| `product` | `GV`, `GTa`, `GTe`, or `ALL` for opens, which EXPA doesn't split (CHECK `ck_expa_count_product`) |
| `stage` | `open`, `applied`, `accepted`, `approved`, `approval_broken`, `realised`, `realisation_broken`, `finished`, `completed` (CHECK `ck_expa_count_stage`) |
| `applications` | EXPA's `doc_count`. What reports add up |
| `people` | Unique people **in that week only**: never added across weeks. NULL for opens |
| `synced_at` | When this row came from EXPA |

Unique on (`lc_id`, `week_start`, `product`, `stage`); `applications` and `people` can't be
negative (`ck_expa_count_not_negative`); index on `week_start`.

### `expa_monthly`: sign-ups and process times

| Column | Meaning |
|---|---|
| `lc_id`, `month` | The LC and the 1st of the month (CHECK `ck_expa_monthly_first_of_month`) |
| `product` | `GV`, `GTa`, `GTe` or `ALL` (`ck_expa_monthly_product`) |
| `measure` | `sign_ups` (EOIs, product `ALL` only), or a process time: `open_to_applied`, `applied_to_accepted`, `accepted_to_approved` (`ck_expa_monthly_measure`) |
| `value` | Sign-ups, or days. NULL = EXPA had no data (it sends 0.0 for that) |
| `synced_at` | When this row came from EXPA |

Unique on (`lc_id`, `month`, `product`, `measure`).

- **A sync replaces, never adds:** for each week and month it covers, every LC's rows are
  deleted and written again, with 0 for cells EXPA didn't mention
  (`app/repositories/exchange.py::replace_counts`, `replace_monthly`). All in one
  transaction, after every EXPA call has succeeded.
- **The metrics read these through one map**, `EXPA_METRIC_SOURCES`: oGV, oGTa and oGTe
  metrics read their product; oGX metrics add up the three products (process times:
  `ALL`); opens and EOIs are one shared number.
- No cascades. No audit entry: a sync is nobody's action on personal data, and
  `synced_at` records it.

## `home_chart_default`

Which KPI the homepage chart plots for a function
when the viewer doesn't pick one (spec §2A.4). How Home uses it: `docs/home-page.md`
(the Data page's report names it as `homeMetricKey`). The original decision is in
`docs/home-chart.md`.

| Column | Purpose |
|---|---|
| `function_id` | PK, → `function`. The PK *is* the function, so the database itself allows at most one default per function |
| `attribute_id` | → `attribute`: the default KPI |

A function with no row has no default: the chart shows "No data exists" until the
viewer picks a KPI.

**Why a separate table, not `function.default_kpi_id`.** `attribute.function_id`
already points at `function`. A column pointing back would make the two tables
reference each other, which needs `use_alter` in SQLAlchemy and a three-step seed
order. A lookup table keeps every FK one-way, and can grow (e.g. a different default
per position level) without touching `function`.

**What the FK can't check.** The attribute must be an active KPI the function can
use (the `function_metric` rule above).
`app/repositories/kpi.py::set_home_chart_default` checks that and is the only write
path. If a KPI is deactivated or moved to another function *after* being set as a
default, the row is left alone, and `resolve_home_chart_kpi` treats it as "no default"
rather than an error.

## Foreign keys and what deleting protects against

None of the foreign keys in this migration cascade on delete. Concretely,
you cannot delete an `lc`, `position`, `function`, `term`, or `person` row
while any `membership` still points at it — the database will reject it.
This is deliberate: it's the enforcement mechanism behind spec §1.5's rule
that lookup values and entities are *deactivated*, never deleted, once they
have history. If a table genuinely needs to disappear (e.g. an LC created by
mistake, with zero memberships), delete it directly; the FK constraint only
blocks the case where doing so would silently corrupt historical records.
The same applies to `attribute` and `kpi_record`: you cannot delete an
`attribute` row while any `attribute_value` or `kpi_record` still references
it — deactivate it instead (`attribute.active = false`). `attribute_value`
is the one exception to "every FK here is enforced": `entity_id` cannot be a
real FK at all (see "EAV" above), so that particular link relies on
`app/repositories/attribute.py` being the only write path rather than on the
database.

## Seed data

`position` and `function` hold the lists in spec §2: seven positions with a level
and rank, and seventeen functions (spec §2's fifteen with MX replacing TM, plus MKT
and EwA, Tech Lead decision 2026-12-09). Positions and functions stay
runtime-editable (spec §1.5).

Two places put them there:

- **Migration `0001_initial_schema`** inserts them. (Before the squash, a data
  migration replaced the first seed's placeholder functions: `igv`, `igte`,
  `ogta_oget`, `fnl`, `pmim_digital`, `mxp`. They were deleted, a one-off since no
  database held data. From now on a retired lookup is set inactive, never deleted,
  spec §1.5.)
- **`backend/app/seeds/seed_lookups.py`** has the same lists, but only inserts keys
  that are missing. On a migrated database it adds nothing. It never updates or
  deletes, so it can't undo an admin's edits.

`backend/tests/test_seed_alignment.py` checks the database, the migration's lists and
the seed's lists all agree. To change the lists on existing databases, write a new
data migration and update the seed and that test in the same PR.

The seed script is idempotent (checks existing `key`s before inserting), so
running `make seed` more than once is safe.
**No custom fields are seeded** (Tech Lead, 2026-12-22). `backend/app/seeds/seed_attributes.py`
used to seed three placeholders (shirt size, dietary requirements, onboarding
complete); it now deactivates them on databases that have them (never deleted, values
kept). Profile hides "About you" while there are no active person fields. The real
list is still open (spec §12 item 3); when it's decided, admins add the fields in the
Admin console. Dietary requirements was dropped partly because it's health
information, which the Privacy Act treats as sensitive.

**The KPI catalog is `backend/app/seeds/seed_metrics.py`** (MVP task 1.6, decision D1).
It is the real list: the lead measures from the Tech Lead's metrics template, the lag
measures on MC's goal sheet, and the EXPA numbers goals point at.

- **One row per metric**, linked to every function that uses it (`function_metric`).
  BD and ER never share a key: they target different partner markets.
- **Inactive means "not typed into Tracking"**, not "unused". EXPA numbers (keys start
  with `expa_`, filled by `make expa-sync`) and SONA numbers (revenue, contracts,
  MoUs, partner/delegate NPS, HR size) are seeded inactive. They still have goals.
  Note that an inactive metric takes no new `kpi_record` rows (`validate_and_coerce`),
  so SONA's linked numbers (task 6.3) need a write path that allows them.
- **Insert-only:** a key already in the database is skipped, so its label,
  description, links and active flag stay as an admin left them. A key never changes;
  fix a label instead.
- **Home defaults** are set when a function has none, or when its default is
  inactive or an old placeholder. An admin's choice is never replaced.
- The first seed's three placeholder KPIs (`ol_signups`, `ep_interviews`,
  `eps_matched`) are **deactivated, not deleted**. A default still pointing at one is
  moved or cleared first.
- The national sheet's "CC Booked" / "CC Sat" are `ec_booked` / `ec_sat`: **exchange
  chats**, a meeting with a potential EP to explain the exchange products and
  recommend projects.
- Event NPS is averaged across weeks, not weighted by the number of events. That's
  accepted for the demo.

### The demo seed (`make seed-demo`)

`backend/app/seeds/seed_demo.py` fills a database with a **fictional** AIESEC
Australia for demos and local work (MVP task 1.7). The shape (who exists and what
they record) is in `demo_plan.py`, which has no database code; `seed_demo.py` writes
it.

- **What it creates:** the LCs USYD, UNSW, UTS, MQ, MU, MON, RMIT and UWA plus the
  MC (with short codes and EXPA office ids; Murdoch is not seeded), the terms 26.1,
  26.2, 27.1, 27.2 and MC 2026/27, about 105 people, weekly KPI records from the
  week of 1 June 2026 to last week, and function, team and member goals for MU.
  - MU is in full: an LCP, seven LCVPs, seven teams (oGV, oGTa, BnM) and BD/ER
    members. Other LCs have an LCP, oGV and BnM LCVPs and a few members.
  - The MC has an MCP, MCVPs for BD, BnM, oGX and OD, one MCVP with a double role
    (MX and FnG: one person, two memberships), and three MC Directors as regional
    directors (NSW, VIC, WA RD). There is no region field, so their region exists
    only in the demo's roster. *Open:* should an RD only see their state's LCs?
- **Fictional only:** names come from fixed lists, and emails are at `@demo.invalid`,
  a domain that can never receive mail (RFC 2606). That domain is also how the seed
  recognises its own data.
- **The same every time:** a fixed random seed (2026), so every laptop gets the same
  demo. Each weekly value has its own random stream (person, metric, week), so seeding
  a week later adds a week without changing earlier numbers. Changing a rule in
  `demo_plan.py` changes every number.
- **Through the app's own rules:** everything goes through `add_member`,
  `create_team`, `record_kpi` and `set_goal`. The one exception is the first MC
  President, inserted directly because adding anyone needs an actor with permission;
  that is audit-logged as `seed.bootstrap`.
- **Refuses to run twice.** There is no reset option: the audit log is append-only and
  people are never hard-deleted. To start over locally:
  `docker compose down -v && make bootstrap && make seed-demo` (this wipes the local
  database).
- **Presenters:** real people who will present sign in as themselves. List them in
  `backend/app/seeds/presenters.local.csv` (git-ignored, **never commit it**) with the
  columns `email,full_name,lc_short_code,position_key,function_key` (`MC` for the MC;
  empty function for LCP, MCP or MCD). Each gets a 27.1 membership, or the MC term
  for an MC position. The file is checked before anything is written (codes, a
  position that suits the LC or MC, functions for VPs and none for presidents and
  directors, one row per person except an MC double role), and an error names the
  line. It's also listed in `backend/.dockerignore`, so no image carries it. One
  person can't hold an LC and an MC membership at the same time (spec §3.6), so use
  two people to show both views.

## Known differences from the spec

The spec (`docs/membership-tool-requirements-spec.md`) has moved ahead of the
initial migration. Everything above describes what is **implemented**. This
table lists what the spec now expects instead, so a developer picking up the
schema work knows what to change. Fix these in a migration and update this doc in
the same PR.

| Area | Implemented now | Spec target |
|---|---|---|
| `person` contact data | `personal_email` and `phone` columns | Removed. Only `aiesec_email` is collected (spec §4.1, §10) |
| `person` name | One `full_name` column | First and last name (spec §2A.5) |
| `person.timezone` | Added, set from the LC of the most recent membership | Same (spec §4.1) |
| `lc.state` | Added (nullable, FK to `state_timezone`) | Same (spec §4.1) |
| `membership.end_date` | Nullable | Required when adding a membership (spec §5.3) |
| `position.rank` | **Done** (DEV-0049): higher number = higher position | Same (spec §2) |
| `position.level`, `position.can_add_same_rank` | Added and filled in for the spec §2 keys (DEV-0049). No trigger yet | A trigger enforcing the level-match rule (spec §3.6, §3.4) |
| `audit_log` protection | **Done:** triggers (`0001`) and grants (`0012`). The separate database users are created with the Cloud SQL instance | Same (spec §8.4; GCP design §5.3) |

Two things to watch when changing seeds:

- `seed_lookups.py` only **inserts** keys that don't exist yet. Re-running it will
  **not** change existing rows. To change the positions or functions on existing
  databases, write a new data migration (matching rows by `key`), and deactivate (don't
  delete) retired functions (spec §1.5).
- `lc.type` is stored as `'LC'` / `'MC'` (uppercase). The spec's lowercase
  `lc` / `mc` is informal wording, so keep the implemented values.

The `permission_matrix` and `deletion_request` tables are not built yet
(`attribute`, `attribute_value` and `kpi_record` are — see above). Until
`permission_matrix` exists, grants live in code as
`BASELINE_PERMISSION_MATRIX` in `app/core/permissions.py`. Its model file
`backend/app/models/permission.py` is an empty stub, and `deletion_request`
goes in `privacy.py`, next to `audit_log`. Build them to the spec directly.

## Repository layer

`backend/app/repositories/membership.py` holds query functions over
`membership`, starting with `get_active_memberships_for_person`.
`backend/app/repositories/attribute.py` is the write/read path for
`attribute_value` (`set_attribute_value`, `get_attribute_value`,
`validate_and_coerce`) — see "EAV" above for why writes must go through here
rather than constructing rows directly — and for the catalog itself
(`list_attributes`, `create_attribute`, `update_attribute`,
`deactivate_attribute`, `activate_attribute`; see "Editing the catalog").
`backend/app/repositories/person.py` reads and edits the signed-in person's own
custom fields and lists their position history (see "Editing your own custom fields" above).
`backend/app/repositories/admin_people.py` is the Admin console's People and
Memberships screens (DEV-47): add, edit, deactivate and reactivate people; list,
assign, correct and end memberships. It shares the overlap, MC→LC and transfer
rules with the main app's Add member through `membership_conflict` and
`end_memberships_in_other_lcs` in `membership.py`, so the two can't drift apart.
`backend/app/repositories/kpi.py`
is the write path and rollup query for `kpi_record` (`record_kpi`,
`rollup_by_function`). As more tickets add read patterns (e.g. "all memberships
for an LC", "who leads this team"), add functions to the relevant file
rather than writing ad-hoc queries in API route handlers — keeps query logic
in one place and testable independent of FastAPI.

Tests (`backend/tests/test_membership_repository.py`,
`test_attribute_repository.py`, `test_kpi_repository.py`) run against the
real migrated schema via `app.db.session.engine`, each wrapped in a
transaction that's rolled back afterwards
(`backend/tests/conftest.py::db_session`) so tests don't leave data behind or
depend on each other.
