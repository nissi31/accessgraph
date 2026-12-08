"""Shared pytest fixtures. Lives at the project root so pytest adds
this directory to sys.path, making `import app` work from tests/."""
import pytest

from app import graph
from app.db import SessionLocal, reset_db


@pytest.fixture()
def session():
    reset_db()
    graph.invalidate_cache()
    s = SessionLocal()
    yield s
    s.close()
