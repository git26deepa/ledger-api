import os
import subprocess
import sys
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError

from app.config import DATABASE_URL


def run_alembic(url, *args):
    env = {**os.environ, "DATABASE_URL": url}
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        env=env, capture_output=True, text=True,
    )


@pytest.fixture
def scratch_url():
    """Create an empty throwaway database, and drop it after the test."""
    name = f"migration_test_{uuid.uuid4().hex[:8]}"
    base = make_url(DATABASE_URL)
    admin = create_engine(base.set(database=base.database), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    yield base.set(database=name).render_as_string(hide_password=False)
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def test_migrations_build_the_schema_from_scratch(scratch_url):
    result = run_alembic(scratch_url, "upgrade", "head")
    assert result.returncode == 0, result.stderr

    engine = create_engine(scratch_url)
    with engine.begin() as conn:
        tables = {r[0] for r in conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))}
        assert {"users", "accounts", "transfers", "ledger_entries"} <= tables

        # the seeded Bank account exists
        bank = conn.execute(text(
            "SELECT count(*) FROM accounts WHERE is_system")).scalar()
        assert bank == 1

        # the append-only triggers block updates, deletes and truncates
        conn.execute(text("INSERT INTO accounts (owner_name) VALUES ('a'), ('b')"))
        ids = [r[0] for r in conn.execute(text(
            "SELECT id FROM accounts WHERE NOT is_system ORDER BY id"))]
        conn.execute(text(
            "INSERT INTO transfers (from_account_id, to_account_id, amount, idempotency_key) "
            "VALUES (:a, :b, 100, 'k')"), {"a": ids[0], "b": ids[1]})
        transfer_id = conn.execute(text("SELECT id FROM transfers")).scalar()
        conn.execute(text(
            "INSERT INTO ledger_entries (transfer_id, account_id, amount) "
            "VALUES (:t, :a, -100)"), {"t": transfer_id, "a": ids[0]})

    for statement in ("UPDATE ledger_entries SET amount = 0",
                      "DELETE FROM ledger_entries",
                      "TRUNCATE ledger_entries"):
        with pytest.raises(DBAPIError, match="append-only"):
            with engine.begin() as conn:
                conn.execute(text(statement))
    engine.dispose()


def test_migrations_can_be_undone_and_reapplied(scratch_url):
    assert run_alembic(scratch_url, "upgrade", "head").returncode == 0
    assert run_alembic(scratch_url, "downgrade", "base").returncode == 0
    assert run_alembic(scratch_url, "upgrade", "head").returncode == 0
