from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import Account, LedgerEntry, Transfer
from app.services import (
    AccountNotFoundError,
    IdempotencyConflictError,
    InsufficientFundsError,
    SameAccountError,
    execute_transfer,
)


def balance_of(db, account_id):
    return db.scalar(select(Account.balance).where(Account.id == account_id))


def assert_books_balance(db):
    """The ledger promise: entries sum to zero, and every balance equals its entries."""
    total = db.scalar(select(func.coalesce(func.sum(LedgerEntry.amount), 0)))
    assert total == 0
    rows = db.execute(
        select(Account.id, Account.balance, func.coalesce(func.sum(LedgerEntry.amount), 0))
        .outerjoin(LedgerEntry, LedgerEntry.account_id == Account.id)
        .group_by(Account.id)
    ).all()
    for account_id, bal, from_entries in rows:
        assert bal == from_entries, f"account {account_id}: balance {bal} != entries {from_entries}"


def test_transfer_moves_money_and_writes_two_entries(db, make_account):
    a = make_account("a", balance=1000)
    b = make_account("b")

    transfer = execute_transfer(db, a, b, 300, "k1")

    assert balance_of(db, a) == 700
    assert balance_of(db, b) == 300
    entries = db.scalars(select(LedgerEntry).where(LedgerEntry.transfer_id == transfer.id)).all()
    assert sorted(e.amount for e in entries) == [-300, 300]
    assert_books_balance(db)


def test_insufficient_funds_changes_nothing(db, make_account):
    a = make_account("a", balance=100)
    b = make_account("b")

    with pytest.raises(InsufficientFundsError):
        execute_transfer(db, a, b, 101, "k1")
    db.rollback()  # the API's session does this automatically when the request ends

    assert balance_of(db, a) == 100
    assert balance_of(db, b) == 0
    assert db.scalar(select(func.count()).select_from(Transfer).where(Transfer.idempotency_key == "k1")) == 0


def test_same_account_is_rejected(db, make_account):
    a = make_account("a", balance=100)
    with pytest.raises(SameAccountError):
        execute_transfer(db, a, a, 10, "k1")


def test_unknown_account_is_rejected(db, make_account):
    a = make_account("a", balance=100)
    with pytest.raises(AccountNotFoundError):
        execute_transfer(db, a, 9999, 10, "k1")
    db.rollback()


def test_same_key_replays_the_original_transfer(db, make_account):
    a = make_account("a", balance=1000)
    b = make_account("b")

    first = execute_transfer(db, a, b, 300, "k1")
    second = execute_transfer(db, a, b, 300, "k1")

    assert first.id == second.id
    assert balance_of(db, a) == 700  # money moved once, not twice
    assert balance_of(db, b) == 300


def test_same_key_with_different_details_is_a_conflict(db, make_account):
    a = make_account("a", balance=1000)
    b = make_account("b")
    execute_transfer(db, a, b, 300, "k1")

    with pytest.raises(IdempotencyConflictError):
        execute_transfer(db, a, b, 400, "k1")
    db.rollback()

    assert balance_of(db, a) == 700


def test_concurrent_transfers_never_overspend(make_account):
    sender = make_account("sender", balance=1000)
    receiver = make_account("receiver")

    def attempt(i):
        session = SessionLocal()
        try:
            execute_transfer(session, sender, receiver, 100, f"race-{i}")
            return "ok"
        except InsufficientFundsError:
            return "rejected"
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=30) as pool:
        results = list(pool.map(attempt, range(30)))

    assert results.count("ok") == 10
    assert results.count("rejected") == 20
    with SessionLocal() as session:
        assert balance_of(session, sender) == 0
        assert balance_of(session, receiver) == 1000
        assert_books_balance(session)


def test_same_key_sent_concurrently_creates_one_transfer(make_account):
    sender = make_account("sender", balance=1000)
    receiver = make_account("receiver")

    def attempt(_):
        session = SessionLocal()
        try:
            return execute_transfer(session, sender, receiver, 100, "same-key").id
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=10) as pool:
        ids = set(pool.map(attempt, range(10)))

    assert len(ids) == 1
    with SessionLocal() as session:
        assert balance_of(session, sender) == 900
        assert balance_of(session, receiver) == 100
        assert_books_balance(session)

def test_opposite_transfers_do_not_deadlock(make_account):
    a = make_account("a", balance=10_000)
    b = make_account("b", balance=10_000)

    def attempt(i):
        session = SessionLocal()
        try:
            if i % 2 == 0:
                execute_transfer(session, a, b, 100, f"ab-{i}")
            else:
                execute_transfer(session, b, a, 100, f"ba-{i}")
            return "ok"
        except Exception as exc:  # a deadlock would show up here
            return type(exc).__name__
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(40)))

    assert results == ["ok"] * 40
    with SessionLocal() as session:
        assert balance_of(session, a) == 10_000  # 20 sent out, 20 received
        assert balance_of(session, b) == 10_000
        assert_books_balance(session)


def test_opposite_transfers_do_not_deadlock(make_account):
    a = make_account("a", balance=10_000)
    b = make_account("b", balance=10_000)

    def attempt(i):
        session = SessionLocal()
        try:
            if i % 2 == 0:
                execute_transfer(session, a, b, 100, f"ab-{i}")
            else:
                execute_transfer(session, b, a, 100, f"ba-{i}")
            return "ok"
        except Exception as exc:  # a deadlock would show up here
            return type(exc).__name__
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(40)))

    assert results == ["ok"] * 40
    with SessionLocal() as session:
        assert balance_of(session, a) == 10_000  # 20 sent out, 20 received
        assert balance_of(session, b) == 10_000
        assert_books_balance(session)


def test_opposite_transfers_do_not_deadlock(make_account):
    a = make_account("a", balance=10_000)
    b = make_account("b", balance=10_000)

    def attempt(i):
        session = SessionLocal()
        try:
            if i % 2 == 0:
                execute_transfer(session, a, b, 100, f"ab-{i}")
            else:
                execute_transfer(session, b, a, 100, f"ba-{i}")
            return "ok"
        except Exception as exc:  # a deadlock would show up here
            return type(exc).__name__
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(attempt, range(40)))

    assert results == ["ok"] * 40
    with SessionLocal() as session:
        assert balance_of(session, a) == 10_000  # 20 sent out, 20 received
        assert balance_of(session, b) == 10_000
        assert_books_balance(session)


def test_same_idempotency_key_at_the_same_instant_creates_one_transfer(make_account):
    from threading import Barrier

    a = make_account("a", balance=10_000)
    b = make_account("b", balance=10_000)
    start_together = Barrier(10)

    def attempt(_):
        session = SessionLocal()
        try:
            start_together.wait()  # all 10 requests fire at the same moment
            transfer = execute_transfer(session, a, b, 100, "same-key")
            return transfer.id
        except Exception as exc:
            return type(exc).__name__
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(attempt, range(10)))

    # every request got the same transfer back, and none crashed
    assert len(set(results)) == 1
    assert isinstance(results[0], int)

    with SessionLocal() as session:
        transfers = session.scalar(
            select(func.count()).select_from(Transfer).where(Transfer.from_account_id == a)
        )
        entries = session.scalar(
            select(func.count()).select_from(LedgerEntry).where(LedgerEntry.transfer_id == results[0])
        )
        assert transfers == 1
        assert entries == 2
        assert balance_of(session, a) == 9_900  # charged once, not ten times
        assert balance_of(session, b) == 10_100
        assert_books_balance(session)
