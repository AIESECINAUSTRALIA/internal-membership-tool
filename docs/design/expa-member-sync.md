# EXPA member sync (draft, for review)

**Status:** draft, 2026-12-24. The model is decided. Nothing is built. For v1, not the MVP.
**Question (Tech Lead, 2026-12-24):** could the tool take each LC's structure (who holds
which position and function) from EXPA, instead of LCs adding every person by hand?

**Short answer:** partly. EXPA can be the source of **who holds which role, in which
function, from when to when**. It can't be the source of **teams** or **terms**, and its
data has gaps, so manual Add member has to stay. The rest of this doc says why, and
proposes how the two would live side by side.

## What EXPA has

EXPA's GraphQL API (`gis-api.aiesec.org/graphql`) has `memberPositions(filters:
{office_id})`. One row is one person's position in one office. Fields that matter here:

| EXPA field | What it holds | Our equivalent |
|---|---|---|
| `person { id }` | Stable EXPA person id | `person.expa_id` |
| `person { aiesec_email }` | The AIESEC address (the same field sign-in uses) | `person.aiesec_email` |
| `person { email }` | A relay address (`…@inbound.aiesec.org`), not the real one | none; never use it |
| `role { name }` | `TM`, `TL`, `LCVP`, `LCP`, `MCVP`, `MCP`, `ESTL`, `ESTM` | `position` |
| `committee_department { name }` | E.g. "Outgoing Global Volunteer", "Brand and Marketing" | `function` (by label) |
| `function { name }` | A coarser grouping: "OGX - Outgoing Exchange", "MKT - Marketing" | none; too coarse |
| `start_date`, `end_date` | The position's dates | `membership.start_date`, `end_date` |
| `status` | `active`, `completed`, `terminated` | ended or current |
| `office { id }` | The LC | `lc.expa_office_id` |
| `term { name }` | A yearly label, e.g. "2026-2027" | none (see below) |
| `team_id` | An EXPA team | none (see below) |

## What we found (live, 2026-12-24, MC-level token, counts only)

- **Reachable:** 4,691 positions on record for Australia. **233 are current and
  active**, spread over the active LCs, the expansions and the MC. For MU, 37 positions
  cover today. Every one has an EXPA person id. They belong to 34 people (one holds two
  positions).
- **Emails:** for current MU positions, 31 of 35 have an `@aiesec.net` `aiesec_email`;
  4 have something else. `email` is always a relay address.
- **Roles map cleanly:** TM→`member`, TL→`team_leader`, LCVP→`lcvp`, LCP→`lcp`,
  MCVP→`mcvp`, MCP→`mcp`. `ESTL` and `ESTM` (expansion roles) have no position yet.
- **Departments mostly match our function labels** ("Outgoing Global Volunteer",
  "Business Development", "Brand and Marketing", "Engage with AIESEC"…). Some carry a
  trailing space or an old name ("Promotions and Engagement", "Youth Development"), so the
  mapping needs a lookup table, not string equality.
- **Teams are unusable.** Current MU positions point at EXPA teams called "EB", "EB
  2015", "MC Eagles", even "LC EB Bishkek" (another country's LC). EXPA's own term list
  for MU (`committeeTerms`) stops at 2021/22. LCs don't maintain teams in EXPA.
- **Terms don't match ours.** EXPA labels a yearly "2026-2027". The dates are mostly 1
  Aug → 1 Feb (six months) or Feb → Feb (a year), not our 1 Dec / 1 Jun half-years.
- **Coverage is patchy.** USYD has 7 TLs and 2 TMs recorded but no LCVPs. Some expansions
  have VPs but no LCP. An LC that doesn't update EXPA would have nobody in the tool.

## Proposal

1. **Sync identity, position, function and dates; keep teams and terms in the tool.**
   A sync creates or updates `person` (matched by `expa_id` only, proposal 8) and
   `membership`. It leaves `team_member` alone: teams stay a tool-only concept that TLs
   and VPs manage. The term is worked out from the start date, as Add member already does
   (`_resolve_term_id`). **EXPA is the only way in** (Tech Lead, 2026-12-24): someone
   who isn't in EXPA is added there first. Add member then brings them in, checked
   against EXPA at that moment (proposal 5).
2. **Two kinds of membership** (Tech Lead, 2026-12-24). Each membership records where it
   came from (`source = 'expa' | 'manual'`):

   | | **EXPA memberships** | **Additional memberships** |
   |---|---|---|
   | Made by | The sync | Add member in the tool |
   | What it is | The person's official position | The same position in another function, so they can track data for it |
   | Changed by | Only EXPA. Edit details refuses it: "Change this in EXPA" | The tool, as today |
   | Ends when | EXPA ends the position | Its own end date, or when the person leaves (below) |

   There is nothing to conflict over. EXPA always decides the official position, and the
   tool only adds functions on top.
3. **EXPA decides the hierarchy; only the function varies** (Tech Lead, 2026-12-24).
   Position is what gives access, so it always comes from EXPA:
   - **An additional membership has the person's current EXPA position.** Add member,
     for someone linked to EXPA, offers only that position, and only functions they
     don't already hold. An LCVP of oGV in EXPA can get an additional LCVP membership
     for BD, but never an extra TL or LCP membership.
   - **The same position and function they already hold in EXPA is refused** (Tech Lead,
     2026-12-24): "They already hold this in EXPA."
   - **A promotion or demotion in EXPA carries over.** When the sync sees a person's
     EXPA position change, it ends their additional memberships in the old position and
     reports them. An LCVP adds them again in the new position if still needed.
   - **Nobody joins the tool without EXPA** (Tech Lead, 2026-12-24). Add member checks
     EXPA live (proposal 5). Someone not in the LC on EXPA is refused: "They aren't in
     <LC> on EXPA. Add them there first."
4. **Leaving ends all access** (Tech Lead, 2026-12-24). When EXPA ends a synced position
   (completed, terminated, or a changed end date), the sync sets the membership's end
   date to EXPA's. If the person then has no current EXPA position at all, the sync also
   ends their additional memberships on the same date. Each end is audited.
5. **The sync happens when someone is added** (Tech Lead, 2026-12-24). There is no
   separate bulk import. **The adder picks the person from the LC's EXPA list**
   (Tech Lead, 2026-12-24), instead of typing an email:
   1. Opening Add member fetches the LC's current positions from EXPA (`memberPositions`
      filtered by the LC's office id: one call, about 40 rows for MU).
   2. The form shows them as a searchable list: name and EXPA position, e.g. "Sam Lee —
      TL, oGV". It's only the adder's own LC, people they can already see in EXPA, and
      never EXPA as a whole. Nothing is typed, so nothing can be probed.
   3. Someone missing from the list isn't in the LC on EXPA. The form says: "Not in the
      list? Add them in EXPA first."
   4. The adder picks the person, the position and the function. On "Add", the backend
      fetches that person's EXPA positions again (the list may be stale), creates or
      updates the `person` (EXPA id, name, and AIESEC email if EXPA has one) and brings
      in their EXPA memberships for that LC (`source = 'expa'`, EXPA's dates).
   5. checks the request against EXPA:
      - same position and function as in EXPA: that EXPA membership is what gets added;
        if it's already in the tool: "They already hold this in EXPA.";
      - same position, another function: an additional membership, with the form's
        dates;
      - another position: "EXPA has them as <position>. Change it in EXPA first."

   If EXPA can't be reached, Add member refuses with "Can't reach EXPA right now. Try
   again later." and adds nothing. Names and emails come from EXPA, so the form stops
   asking for them.

   **Keeping it current.** The same refresh, for one person, also runs at **sign-in**,
   so a promotion, demotion or departure in EXPA changes their access the next time they
   sign in (proposals 3 and 4). People who left and never sign in again would still be
   counted, so the Admin console also gets a **"Refresh from EXPA"** button per LC (with
   a dry-run report first, below).
6. **Mappings are data.** Two small lookup tables:
   - `expa_role_map(role_name → position_key)`;
   - `expa_department_map(department_name → function_key)`.

   Admins edit them in the Admin console, as the project's rules require ("lookup tables
   over hardcoding"). An unmapped value skips the row and shows up in the sync report.
   The expansion roles are mapped there too (Tech Lead, 2026-12-24): by default
   `ESTL → team_leader` and `ESTM → member`. No new positions are added.
7. **The per-LC refresh shows a report first.** An admin presses "Refresh from EXPA" and sees a dry-run
   report (counts per LC: new, changed, ended, skipped and why) before applying it. A
   schedule comes later, if ever: automated jobs are a Phase 2 non-goal.
8. **People are matched by EXPA id only, at sign-in too** (Tech Lead, 2026-12-24).
   - The email is no longer a key. EXPA's person id (`person.expa_id`) is.
   - Store the `@aiesec.net` address when EXPA has one, and nothing otherwise. Never
     the personal email: the project rule is to collect only an AIESEC email.
   - Sign-in stops requiring an `@aiesec.net` address (today `get_current_person` in
     `backend/app/core/auth.py` refuses anyone without one, via `ALLOWED_EMAIL_DOMAINS`).
     Someone can sign in once they're in the tool, i.e. once an LC has added them, and
     they're matched by EXPA id. So the 4 of 35 current MU positions with no AIESEC
     address in EXPA can be added and can sign in.
   - **This changes code that exists:** auth, and `person.aiesec_email`, which is
     required and unique today, becomes optional (a migration; expand first, as the
     deploy rules require). The Admin console's Add person (email only) goes away or
     becomes the same EXPA picker. It's its own ticket, before the sync.

## Privacy and environments

- This is **real member data**. It runs on **prod only**, and only once the DEV-86 gate
  is met. **Dev never holds it**: on dev the sync is off, or reads EXPA staging, which
  has no real people.
- It reads only the fields above plus the name (`person { first_name last_name }`).
  Nothing else about the person: no phone, no birthday, no personal email.
- Add member shows the adder the names and EXPA positions of their own LC only, which
  they can already see in EXPA. The list isn't stored.
- The token is an MC-level EXPA token kept in Secret Manager, owned by the shared MC
  developer account, never a personal one.
- Every create, change and end is written to `audit_log` like a manual change, with the
  actor recorded as the sync.

## Decided (Tech Lead, 2026-12-24)

- EXPA is the only way in: someone not in EXPA is added there first (proposals 1, 3).
- The sync runs live: at Add member, at sign-in, and from the per-LC refresh button
  (proposal 5).
- LCs must keep their people on EXPA to use the tool for them.
- **Switch-over: EXPA first, no exceptions.** When the sync goes live, a membership
  added by hand before it that can't be matched to an EXPA position in its LC is ended
  (audited). The LC adds the person in EXPA, then adds them again in the tool.
- Two kinds of membership: EXPA ones and additional ones (proposal 2).
- EXPA decides the position; additional memberships vary only by function, and a
  duplicate of an EXPA membership is refused (proposal 3).
- Add member picks the person from the LC's EXPA list; no email is typed (proposal 5).
- People are matched by EXPA id only, at sign-in too; the AIESEC email is stored when
  EXPA has one, and is no longer required (proposal 8).
- Leaving AIESEC in EXPA ends all access, additional memberships included (proposal 4).
- ESTL and ESTM are mapped through the lookup table (proposal 6).
- **Headcount counts people, not memberships**, so someone with an additional
  membership is counted once. Applies to the Members list totals, dashboards and
  reports (steps 6+ of `docs/mvp-definition.md`).

## Still open

Nothing about the model. What's left is for the ticket: the EXPA error cases (timeouts,
a token without access to an LC) and the wording of each message.

## Not decided here

When to build it: the step 3–9 MVP work comes first. This doc is the starting point for a
v1 ticket.
