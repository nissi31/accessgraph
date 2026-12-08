"""Database engine and session setup."""
from __future__ import annotations

import os

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

# Overridable so Lambda can point SQLite at /tmp (the only writable path
# there). Users/groups/policies stay in SQLite; only the audit log moves
# to DynamoDB -- see app/audit.py and the README's "Limitations" section.
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./accessgraph.db")

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


def init_db() -> None:
    """Create all tables. Safe to call multiple times."""
    from app import models  # noqa: F401  (ensure models are registered on Base)
    Base.metadata.create_all(bind=engine)


def reset_db() -> None:
    """Drop and recreate all tables. Used by tests and the seed script."""
    from app import models  # noqa: F401
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
