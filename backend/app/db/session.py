"""SQLAlchemy engine and session factory.

The connection string comes from `DATABASE_URL` (see `.env.example`) — the
same environment variable `migrations/env.py` reads, so the app, Alembic, and
the test suite always target the same database.
"""

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Each running copy of the API keeps at most 5 + 2 = 7 connections. The smallest Cloud SQL
# instance allows only a few dozen in total, shared by dev, prod and migrations. Before
# raising this or Cloud Run's max instances, do the sum in docs/design/gcp-deployment.md §5.2.
engine = create_engine(os.environ["DATABASE_URL"], pool_size=5, max_overflow=2)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
