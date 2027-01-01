# Changing the database

What to do when a pull request changes the database structure: a new table, a new column, or
a renamed or removed one. Written for someone with no prior context.

> **Status (2027-01-01):** the rules here apply now. The migration job they describe starts
> working once dev is set up ([`deployment.md`](deployment.md), "Setting up dev"). Until then,
> migrations only run locally and in CI.

---

## The short version

1. Make the migration locally, **read the generated file**, and test it.
2. Make sure the code that is live **today** still works after your migration runs.
3. Merge. The deploy runs the migration, then releases the new code.
4. Never run `alembic downgrade` on a deployed database. Fix forward with a new migration.

## Making a migration

```bash
make migration name="short description"   # writes a file in backend/migrations/versions/
make migrate                              # applies it to your local database
make test
```

- **Always read the generated file.** Alembic can't recognise a rename: it writes a drop and
  an add, which deletes the data.
- **There must be exactly one head.** See "Pre-push checklist" in `CLAUDE.md`.
- **Never edit a migration that has been merged.** Add a new one on top.
- **New tables need no extra grants.** The app gets access to them automatically (see "Who
  runs what" below). If a table must be read-only or append-only for the app, `REVOKE` the
  extra rights in the same migration, as `0012` does for `audit_log`.

## How a migration reaches a deployed database

A **migration job** (a Cloud Run Job, `membership-tool-migrate-dev` or `-prod`) runs
`alembic upgrade head` using the new release's image, **before** the new code goes live:

```
build the image → run the migration job → release the new code
                        │
                        └─ if it fails, the deploy stops and the old code keeps running
```

- **dev:** on every merge to `main`.
- **prod:** as part of an approved release, after a backup.

## Expand, then contract

For a short time, the **old code runs on the new database**. It also does after a rollback,
because rolling back changes the code and not the database. So every migration must work
with the previous release:

| Change | Safe in one release? |
|---|---|
| Add a table, or a column that can be empty | Yes |
| Add a required column | Only with a default. The old code doesn't know to fill it in |
| Rename or remove a column or table | **No.** The old code still uses it |
| Make an existing column required | **No**, unless the live code already always fills it in |

**Example: renaming `person.join_date` to `joined_on`.** The column is required, so one rename
would break the live code the moment it ran. Done safely, it takes four releases:

| Release | The migration | The code |
|---|---|---|
| 1 | Adds `joined_on` (can be empty) and copies the dates into it | Writes both columns, still reads `join_date` |
| 2 | Copies again, only where `joined_on` is empty | Reads `joined_on`, still writes both |
| 3 | Lets `join_date` be empty | Stops using `join_date` |
| 4 | Drops `join_date`, and makes `joined_on` required | No change |

Why each step is needed:
- **Release 2 copies again** because release 1's migration ran while the old code was still
  adding people without a `joined_on`.
- **Release 3 lets `join_date` be empty** because it's required. Otherwise, adding a person
  fails as soon as the code stops filling it in.
- **Each release works with the one before it**, so you can always roll back by one. Don't
  roll back by two.

That's a lot of work for a nicer name. **Usually the right answer is not to rename**: change
the label people see on screen and leave the column alone.

## Never downgrade a deployed database

A downgrade that drops a column deletes everything in it. `downgrade()` functions are only
for local work.

| What went wrong | What to do |
|---|---|
| The migration failed | Nothing changed: Postgres undoes a failed migration completely. Read the job's log, fix the migration in a new PR |
| The migration worked, but the new code is broken | Roll back the code only. It works, because of the rule above |
| The structure is wrong | Write a new migration that corrects it |
| Data was damaged | Restore to a point in time. Backups go back 7 days |

## Who runs what

Two database users per environment, so the app can't change its own tables:

| User | Used by | Can |
|---|---|---|
| `membership_tool_migrator_<env>` | the migration job only | create and change tables (it owns them) |
| `membership_tool_app_<env>` | the running app | read and write rows, through the shared role `membership_tool_runtime` |

More detail: [`data-model.md`](data-model.md), "Database roles".

**Every migration must run as the migrator.** The automatic access to new tables only covers
tables that the migrator made. A table created by hand as another user would be invisible to
the app.

Locally and in CI there is one superuser that does both jobs.
`backend/tests/test_runtime_role.py` switches to the app's role to check its limits.

## New reference data

Positions, functions and metrics come from seed scripts, which don't run on a deploy. If your
PR adds rows that a deployed database needs, insert them in the migration, as `0011` does.
