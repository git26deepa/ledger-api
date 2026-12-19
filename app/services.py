from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Account, LedgerEntry, Transfer


class TransferError(Exception):
    """Base class for everything that can go wrong in a transfer."""


class SameAccountError(TransferError):
    pass


class AccountNotFoundError(TransferError):
    pass


class InsufficientFundsError(TransferError):
    pass


class IdempotencyConflictError(TransferError):
    pass


def _find_by_key(db: Session, key: str):
    return db.scalar(select(Transfer).where(Transfer.idempotency_key == key))


def _replay_or_conflict(existing: Transfer, from_id: int, to_id: int, amount: int):
    if (
        existing.from_account_id == from_id
        and existing.to_account_id == to_id
        and existing.amount == amount
    ):
        return existing
    raise IdempotencyConflictError()


def execute_transfer(
    db: Session, from_id: int, to_id: int, amount: int, idempotency_key: str
) -> Transfer:
    if from_id == to_id:
        raise SameAccountError()

    # Lock both account rows (in id order, to avoid deadlocks) until we commit.
    # populate_existing makes the freshly locked values replace any copy the
    # session loaded earlier, so we never decide based on a stale balance.
    locked = db.scalars(
        select(Account)
        .where(Account.id.in_([from_id, to_id]))
        .order_by(Account.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    by_id = {a.id: a for a in locked}
    sender = by_id.get(from_id)
    receiver = by_id.get(to_id)
    if sender is None or receiver is None:
        raise AccountNotFoundError()

    # Idempotency check comes BEFORE the funds check, so a retry of a transfer
    # that already succeeded still gets its original answer.
    existing = _find_by_key(db, idempotency_key)
    if existing is not None:
        return _replay_or_conflict(existing, from_id, to_id, amount)

    if not sender.is_system and sender.balance < amount:
        raise InsufficientFundsError()

    sender.balance -= amount
    receiver.balance += amount

    transfer = Transfer(
        from_account_id=sender.id,
        to_account_id=receiver.id,
        amount=amount,
        idempotency_key=idempotency_key,
    )
    db.add(transfer)
    try:
        db.flush()  # the UNIQUE constraint on idempotency_key is the final safety net
    except IntegrityError:
        db.rollback()
        existing = _find_by_key(db, idempotency_key)
        if existing is None:
            raise
        return _replay_or_conflict(existing, from_id, to_id, amount)

    db.add_all([
        LedgerEntry(transfer_id=transfer.id, account_id=sender.id, amount=-amount),
        LedgerEntry(transfer_id=transfer.id, account_id=receiver.id, amount=amount),
    ])
    db.commit()
    db.refresh(transfer)
    return transfer