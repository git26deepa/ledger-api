import os

# Point the app at the TEST database before anything imports it.
os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://ledger:ledger_pass@localhost:5432/ledger_test",
)
os.environ["JWT_SECRET"] = "test-secret-not-for-production-use-0123456789abcdef"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.config import DATABASE_URL  # noqa: E402
from app.db import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Account  # noqa: E402
from app.services import execute_transfer  # noqa: E402

# Safety net: never run (and wipe) anything but a test database.
assert DATABASE_URL.endswith("_test"), "Refusing to run tests on a non-test database"

BANK_ID = 1  # the first account created after each reset


@pytest.fixture(scope="session", autouse=True)
def create_tables():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def clean_db():
    """Before every test: empty all tables and create the Bank account (id 1)."""
    with engine.begin() as conn:
        conn.execute(
            text("TRUNCATE TABLE ledger_entries, transfers, accounts, users RESTART IDENTITY CASCADE")
        )
        conn.execute(text("INSERT INTO accounts (owner_name, is_system) VALUES ('Bank', true)"))
    yield


@pytest.fixture
def db():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def make_account(db):
    """Returns a function that creates an account, optionally funded from the Bank."""

    def _make(name="acct", balance=0):
        account = Account(owner_name=name)
        db.add(account)
        db.commit()
        db.refresh(account)
        if balance:
            execute_transfer(db, BANK_ID, account.id, balance, f"fund-{account.id}")
        return account.id

    return _make


@pytest.fixture
def client():
    return TestClient(app)