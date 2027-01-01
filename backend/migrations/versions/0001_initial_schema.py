"""initial_schema

The whole database schema in one migration.

**Why one file.** On 2026-12-09, before any release, the 13 migrations written so far
were squashed into this one (Tech Lead decision): no deployed database had run them,
so their history only made the schema harder to read. From here on, every change is
a new migration on top of this one, as usual. Never edit this file once a deployed
database has run it.

The result is identical to running the old 13: the schema was compared with
`pg_dump --schema-only`, and the lookup rows were compared, before the old files
were removed. The old files are in git history (before the squash commit).

What it creates, besides the tables the models describe:

- **The audit log's protection** (spec §8.4): triggers that reject any UPDATE,
  DELETE or TRUNCATE on `audit_log`, enabled ALWAYS so they can't be bypassed with
  `session_replication_role = replica`.
- **`ix_membership_lc_function_dates`**: an index for LC- and function-scoped,
  date-ranged membership queries. It isn't declared on the model.
- **Lookup rows:** Australia's states and their timezones, the seven positions in
  spec §2 and the seventeen agreed functions (spec §2, Tech Lead decision
  2026-12-09). `app/seeds/seed_lookups.py` holds the same lists as a safety net,
  and `tests/test_seed_alignment.py` checks they agree.

If `make migrate` says it can't find a revision (your database ran the old
migrations), run `docker compose down -v && make bootstrap` to start a fresh local database.

Revision ID: 0001
Revises:
Create Date: 2026-12-09 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Lookup data. A copy, not an import: a migration must keep working however the app
# code changes.

STATE_TIMEZONES: list[tuple[str, str]] = [
    ("NSW", "Australia/Sydney"),
    ("VIC", "Australia/Melbourne"),
    ("QLD", "Australia/Brisbane"),
    ("SA", "Australia/Adelaide"),
    ("WA", "Australia/Perth"),
    ("TAS", "Australia/Hobart"),
    ("ACT", "Australia/Sydney"),
    ("NT", "Australia/Darwin"),
]

# key -> (label, level, rank, can_add_same_rank). Higher rank = higher position.
POSITIONS: dict[str, tuple[str, str, int, bool]] = {
    "member": ("Member", "lc", 1, False),
    "team_leader": ("Team Leader (TL)", "lc", 2, False),
    "lcvp": ("LC Vice President (LCVP)", "lc", 3, False),
    "lcp": ("LC President (LCP)", "lc", 4, True),
    "mcd": ("MC Director (MCD)", "mc", 5, False),
    "mcvp": ("MC Vice President (MCVP)", "mc", 6, False),
    "mcp": ("MC President (MCP)", "mc", 7, True),
}

FUNCTIONS: dict[str, str] = {
    "president": "President",
    "mx": "Membership Experience (MX)",
    "fng": "Finance and Governance (FnG)",
    "od": "Organisational Development (OD)",
    "ogx": "Outgoing Exchange (oGX)",
    "ogv": "Outgoing Global Volunteer (oGV)",
    "ogta": "Outgoing Global Talent (oGTa)",
    "ogte": "Outgoing Global Teacher (oGTe)",
    "bnm": "Brand and Marketing (BnM)",
    "mac": "Marketing and Communications (MaC)",
    "mkt": "Marketing (MKT)",
    "events": "Events",
    "pm": "Physical Marketing (PM)",
    "dm": "Digital Marketing (DM)",
    "bd": "Business Development (BD)",
    "er": "External Relations (ER)",
    "ewa": "Engage with AIESEC (EwA)",
}


def upgrade() -> None:
    _create_tables()
    _protect_audit_log()
    _insert_lookups()


def _create_tables() -> None:
    # --- Append-only audit log (spec §8.4) ------------------------------------
    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("actor_membership_id", sa.Integer(), nullable=True),
        sa.Column("actor_person_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("resource_type", sa.String(), nullable=False),
        sa.Column("resource_id", sa.Integer(), nullable=True),
        sa.Column("summary", sa.String(), nullable=False),
        sa.Column("diff", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_audit_log_created_at"), "audit_log", ["created_at"], unique=False)

    # --- Lookups ----------------------------------------------------------------
    op.create_table(
        "function",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_function_key"), "function", ["key"], unique=True)
    op.create_index(
        "uq_function_label_lower", "function", [sa.literal_column("lower(label)")], unique=True
    )

    op.create_table(
        "position",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("level", sa.String(length=5), nullable=True),
        sa.Column("can_add_same_rank", sa.Boolean(), server_default="false", nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_position_key"), "position", ["key"], unique=True)
    op.create_index(
        "uq_position_label_lower", "position", [sa.literal_column("lower(label)")], unique=True
    )

    op.create_table(
        "state_timezone",
        sa.Column("state", sa.String(), nullable=False),
        sa.Column("timezone", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("state"),
    )

    op.create_table(
        "term",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "lc",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column(
            "type",
            sa.Enum(
                "LC",
                "MC",
                name="lctype",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            nullable=False,
        ),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("state", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["state"], ["state_timezone.state"], name="fk_lc_state_state_timezone"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_lc_name"), "lc", ["name"], unique=True)

    # --- People and sessions ------------------------------------------------------
    op.create_table(
        "person",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("full_name", sa.String(), nullable=False),
        sa.Column("preferred_name", sa.String(), nullable=True),
        sa.Column("aiesec_email", sa.String(), nullable=False),
        sa.Column("personal_email", sa.String(), nullable=True),
        sa.Column("phone", sa.String(), nullable=True),
        sa.Column("join_date", sa.Date(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "ACTIVE",
                "ALUMNUS",
                "INACTIVE",
                "ANONYMISED",
                name="personstatus",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("anonymised_at", sa.DateTime(), nullable=True),
        sa.Column("timezone", sa.String(), server_default="Australia/Melbourne", nullable=False),
        sa.Column("expa_id", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("expa_id", name=op.f("uq_person_expa_id")),
    )
    op.create_index(op.f("ix_person_aiesec_email"), "person", ["aiesec_email"], unique=True)

    op.create_table(
        "user_session",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("person_id", sa.Integer(), nullable=True),
        sa.Column("oauth_state_hash", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["person_id"], ["person.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("oauth_state_hash", name=op.f("uq_user_session_oauth_state_hash")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_user_session_token_hash")),
    )
    op.create_index(
        op.f("ix_user_session_expires_at"), "user_session", ["expires_at"], unique=False
    )

    # --- Attributes (custom fields and KPIs) --------------------------------------
    op.create_table(
        "attribute",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("key", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column(
            "applies_to",
            sa.Enum(
                "PERSON",
                "MEMBERSHIP",
                "KPI",
                name="attributeappliesto",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column(
            "data_type",
            sa.Enum(
                "TEXT",
                "NUMBER",
                "DATE",
                "BOOLEAN",
                "ENUM",
                name="attributedatatype",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            nullable=False,
        ),
        sa.Column("unit", sa.String(), nullable=True),
        sa.Column("enum_options", sa.JSON(), nullable=True),
        sa.Column("validation", sa.JSON(), nullable=True),
        sa.Column("function_id", sa.Integer(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("term_introduced_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["function_id"], ["function.id"]),
        sa.ForeignKeyConstraint(["term_introduced_id"], ["term.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_attribute_key"), "attribute", ["key"], unique=True)

    op.create_table(
        "home_chart_default",
        sa.Column("function_id", sa.Integer(), nullable=False),
        sa.Column("attribute_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["attribute_id"], ["attribute.id"]),
        sa.ForeignKeyConstraint(["function_id"], ["function.id"]),
        sa.PrimaryKeyConstraint("function_id"),
    )

    # --- Memberships and teams ---------------------------------------------------
    op.create_table(
        "membership",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("person_id", sa.Integer(), nullable=False),
        sa.Column("lc_id", sa.Integer(), nullable=False),
        sa.Column("position_id", sa.Integer(), nullable=False),
        sa.Column("function_id", sa.Integer(), nullable=True),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("is_primary", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["function_id"], ["function.id"]),
        sa.ForeignKeyConstraint(["lc_id"], ["lc.id"]),
        sa.ForeignKeyConstraint(["person_id"], ["person.id"]),
        sa.ForeignKeyConstraint(["position_id"], ["position.id"]),
        sa.ForeignKeyConstraint(["term_id"], ["term.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    # For LC- and function-scoped, date-ranged queries (not declared on the model).
    op.create_index(
        "ix_membership_lc_function_dates",
        "membership",
        ["lc_id", "function_id", "start_date", "end_date"],
    )

    op.create_table(
        "attribute_value",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("attribute_id", sa.Integer(), nullable=False),
        sa.Column(
            "entity_type",
            sa.Enum(
                "PERSON",
                "MEMBERSHIP",
                name="attributeentitytype",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column("entity_id", sa.Integer(), nullable=False),
        sa.Column("value_text", sa.String(), nullable=True),
        sa.Column(
            "value_number", sa.Numeric(precision=12, scale=2, asdecimal=False), nullable=True
        ),
        sa.Column("value_date", sa.Date(), nullable=True),
        sa.Column("value_bool", sa.Boolean(), nullable=True),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["attribute_id"], ["attribute.id"]),
        sa.ForeignKeyConstraint(["recorded_by"], ["membership.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "entity_type",
            "entity_id",
            "attribute_id",
            name="uq_attribute_value_entity_attribute",
        ),
    )

    op.create_table(
        "team",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("lc_id", sa.Integer(), nullable=False),
        sa.Column("function_id", sa.Integer(), nullable=False),
        sa.Column("term_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("leader_membership_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["function_id"], ["function.id"]),
        sa.ForeignKeyConstraint(["lc_id"], ["lc.id"]),
        sa.ForeignKeyConstraint(["leader_membership_id"], ["membership.id"]),
        sa.ForeignKeyConstraint(["term_id"], ["term.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "team_member",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=False),
        sa.Column("membership_id", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(["membership_id"], ["membership.id"]),
        sa.ForeignKeyConstraint(["team_id"], ["team.id"]),
        sa.PrimaryKeyConstraint("id"),
    )

    # --- KPI records ---------------------------------------------------------------
    op.create_table(
        "kpi_record",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("attribute_id", sa.Integer(), nullable=False),
        sa.Column("membership_id", sa.Integer(), nullable=False),
        sa.Column("team_id", sa.Integer(), nullable=True),
        sa.Column(
            "value_number", sa.Numeric(precision=12, scale=2, asdecimal=False), nullable=False
        ),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column(
            "source",
            sa.Enum(
                "SELF",
                "LEADER",
                "IMPORT",
                "SYSTEM",
                name="kpisource",
                native_enum=False,
                create_constraint=True,
                length=10,
            ),
            nullable=False,
        ),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("recorded_by", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["attribute_id"], ["attribute.id"]),
        sa.ForeignKeyConstraint(["membership_id"], ["membership.id"]),
        sa.ForeignKeyConstraint(["recorded_by"], ["membership.id"]),
        sa.ForeignKeyConstraint(["team_id"], ["team.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_kpi_record_attribute_membership_period",
        "kpi_record",
        ["attribute_id", "membership_id", "period_start"],
        unique=False,
    )


def _protect_audit_log() -> None:
    """Make `audit_log` append-only in the database itself (spec §8.4)."""
    # One function shared by both triggers: it only ever raises, so any statement
    # that fires it is rejected and its transaction rolled back.
    op.execute(
        """
        CREATE FUNCTION audit_log_block_mutation() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'audit_log is append-only (spec §8.4): % is not allowed',
                TG_OP;
        END;
        $$;
        """
    )
    # Row-level: fires for each row an UPDATE or DELETE touches.
    op.execute(
        """
        CREATE TRIGGER audit_log_no_update_or_delete
        BEFORE UPDATE OR DELETE ON audit_log
        FOR EACH ROW EXECUTE FUNCTION audit_log_block_mutation();
        """
    )
    # TRUNCATE doesn't fire row-level triggers, so it needs its own statement-level
    # one. Otherwise it would empty the log silently.
    op.execute(
        """
        CREATE TRIGGER audit_log_no_truncate
        BEFORE TRUNCATE ON audit_log
        FOR EACH STATEMENT EXECUTE FUNCTION audit_log_block_mutation();
        """
    )
    # By default triggers don't fire when a session sets
    # `session_replication_role = replica`, a one-line bypass. `ENABLE ALWAYS` makes
    # them fire in every mode.
    op.execute("ALTER TABLE audit_log ENABLE ALWAYS TRIGGER audit_log_no_update_or_delete;")
    op.execute("ALTER TABLE audit_log ENABLE ALWAYS TRIGGER audit_log_no_truncate;")


def _insert_lookups() -> None:
    op.bulk_insert(
        sa.table("state_timezone", sa.column("state", sa.String), sa.column("timezone", sa.String)),
        [{"state": state, "timezone": tz} for state, tz in STATE_TIMEZONES],
    )

    op.bulk_insert(
        sa.table(
            "position",
            sa.column("key", sa.String),
            sa.column("label", sa.String),
            sa.column("level", sa.String),
            sa.column("rank", sa.Integer),
            sa.column("can_add_same_rank", sa.Boolean),
            sa.column("active", sa.Boolean),
        ),
        [
            {
                "key": key,
                "label": label,
                "level": level,
                "rank": rank,
                "can_add_same_rank": can_add_same_rank,
                "active": True,
            }
            for key, (label, level, rank, can_add_same_rank) in POSITIONS.items()
        ],
    )

    op.bulk_insert(
        sa.table(
            "function",
            sa.column("key", sa.String),
            sa.column("label", sa.String),
            sa.column("active", sa.Boolean),
        ),
        [{"key": key, "label": label, "active": True} for key, label in FUNCTIONS.items()],
    )


def downgrade() -> None:
    # Drops everything, including the whole audit log. Fine locally; never run it
    # against a deployed database (CLAUDE.md).
    for table in (
        "kpi_record",
        "team_member",
        "team",
        "attribute_value",
        "membership",
        "home_chart_default",
        "attribute",
        "user_session",
        "person",
        "lc",
        "term",
        "state_timezone",
        "position",
        "function",
        "audit_log",
    ):
        op.drop_table(table)  # also drops the table's indexes and triggers
    op.execute("DROP FUNCTION audit_log_block_mutation();")
