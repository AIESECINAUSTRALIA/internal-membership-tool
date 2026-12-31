"""runtime role grants

Gives the shared role `membership_tool_runtime` the rights the running app needs, and no
more: read and write rows in every table, but only add to and read `audit_log`
(spec §8.4). See docs/data-model.md, "Database roles".

Why a shared role: on Cloud SQL the app signs in as `membership_tool_app_dev` or
`membership_tool_app_prod`, and both are members of this one. Migrations only ever name
the shared role, so the same migration works in both databases.

Add-only: it changes no table, so the previous release keeps working.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-31 00:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "membership_tool_runtime"


def upgrade() -> None:
    # Locally and in CI, migrations run as a superuser and create the role here. On
    # Cloud SQL, infra/10-cloudsql.sh has already made it, because the migrator there
    # isn't allowed to create roles. (Postgres has no CREATE ROLE IF NOT EXISTS.)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{ROLE}') THEN
                CREATE ROLE {ROLE} NOLOGIN;
            END IF;
        END
        $$;
        """
    )

    # Tables that exist now. The sequences hand out new ids, so inserts need them.
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {ROLE}")

    # Tables that later migrations create. This only covers tables made by the user
    # running this migration, which is why every migration must run as the migrator.
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {ROLE}"
    )

    # The audit log is append-only. Its triggers already block changes for every user
    # (0001); this is a second layer, so losing one doesn't open the log.
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM {ROLE}")

    # Alembic's own record of which migrations have run. Only the migrator may change it.
    op.execute(f"REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM {ROLE}")


def downgrade() -> None:
    """Local use only: never downgrade a deployed database (docs/database-changes.md).

    The role itself stays. Roles belong to the whole Postgres server, so another
    database on it may still use this one.
    """
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {ROLE}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM {ROLE}"
    )
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ROLE}")
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {ROLE}")
