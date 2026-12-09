# Design: the Positions & functions screens

**Decided:** 2026-11-15 (DEV-0049). **Status:** the Admin console screen is built; the
Settings → Functions screen is not built yet.

## The question

Are the Admin console's "Positions & functions" screen and Settings → Functions (spec
§2A.8) **one screen shown in two places**, or **two screens with different scope**?

**Decision: two separate screens, with different scope and different permission checks.**

## Screen 1: Admin console → Positions & functions

| | |
|---|---|
| Location | `/admin/positions-functions` |
| Permission | `position:manage` |
| Who has it | MC positions (`mcd`, `mcvp`, `mcp`) and future admin positions |
| Manages | **Positions** (label, rank, level, can add same rank, active) **and functions** (label, active) |
| Rank, level, "can add same rank" editable? | Yes |

## Screen 2: Settings → Functions (not built yet)

| | |
|---|---|
| Location | Settings page, Functions tab |
| Permission | `function:manage` |
| Who has it | All MC positions (spec §2A.8) |
| Manages | **Functions only** (label, active). No positions, no ranks |
| Rank, level, "can add same rank" editable? | No |

## Why two screens

- Spec §1.5: "Positions and their ranks stay admin-only."
- Spec §2A.8: "Other organisation-wide administration lives in the Admin console, not here."
- Spec §2A.2: "MC can **also** manage functions from Settings (§2A.8)." The "also" adds a
  second place for functions; it doesn't move positions there.

Settings → Functions is a convenience, so MC can manage functions without going to the
Admin console. It deliberately leaves out positions: a position's **rank decides who may
act on whom** (spec §3.4), so changing it is a higher-risk change that belongs in the more
deliberate Admin console.

## Shared backend

Both screens use the same endpoint for function changes:

- `PATCH /api/v1/functions/{id}`: label and active.

The Admin console also uses:

- `GET /api/v1/positions`, `POST /api/v1/positions`, `PATCH /api/v1/positions/{id}`
- `GET /api/v1/functions`, `POST /api/v1/functions`

The backend checks `function:manage` on function changes and `position:manage` on position
changes. Today the same people (MC positions) hold both, but the checks are separate. A
future admin-only position can be given `position:manage` without `function:manage`, or
the other way round.

## Not built yet

- The Settings → Functions screen.
- The permission matrix as a database table: the permissions are still a baseline in code
  (`backend/app/core/permissions.py`).
