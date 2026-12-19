from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, LedgerEntry
from app.schemas import AccountCreate, AccountOut, EntryPage
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, LedgerEntry, Transfer
from app.schemas import TransferCreate, TransferOut

router = APIRouter(prefix="/transfers", tags=["transfers"])


def find_by_key(db: Session, key: str):
    return db.scalar(select(Transfer).where(Transfer.idempotency_key == key))


def same_request(existing: Transfer, payload: TransferCreate) -> bool:
    return (
        existing.from_account_id == payload.from_account_id
        and existing.to_account_id == payload.to_account_id
        and existing.amount == payload.amount
    )


def replay_or_conflict(existing: Transfer, payload: TransferCreate):
    if same_request(existing, payload):
        return existing
    raise HTTPException(
        status_code=409,
        detail="Idempotency key was already used with different details",
    )


@router.post("", response_model=TransferOut, status_code=201)
def create_transfer(payload: TransferCreate, db: Session = Depends(get_db)):
    if payload.from_account_id == payload.to_account_id:
        raise HTTPException(status_code=400, detail="Cannot transfer to the same account")

    # Lock both account rows (in id order, to avoid deadlocks) until we commit
    locked = db.scalars(
        select(Account)
        .where(Account.id.in_([payload.from_account_id, payload.to_account_id]))
        .order_by(Account.id)
        .with_for_update()
    ).all()
    by_id = {a.id: a for a in locked}
    sender = by_id.get(payload.from_account_id)
    receiver = by_id.get(payload.to_account_id)
    if sender is None or receiver is None:
        raise HTTPException(status_code=404, detail="Account not found")

    # Idempotency check comes BEFORE the funds check, so a retry of a transfer
    # that already succeeded still gets its original answer.
    existing = find_by_key(db, payload.idempotency_key)
    if existing is not None:
        return replay_or_conflict(existing, payload)

    if not sender.is_system and sender.balance < payload.amount:
        raise HTTPException(status_code=422, detail="Insufficient funds")

    sender.balance -= payload.amount
    receiver.balance += payload.amount

    transfer = Transfer(
        from_account_id=sender.id,
        to_account_id=receiver.id,
        amount=payload.amount,
        idempotency_key=payload.idempotency_key,
    )
    db.add(transfer)
    try:
        db.flush()  # the UNIQUE constraint on idempotency_key is the final safety net
    except IntegrityError:
        db.rollback()
        existing = find_by_key(db, payload.idempotency_key)
        if existing is None:
            raise
        return replay_or_conflict(existing, payload)

    db.add_all([
        LedgerEntry(transfer_id=transfer.id, account_id=sender.id, amount=-payload.amount),
        LedgerEntry(transfer_id=transfer.id, account_id=receiver.id, amount=payload.amount),
    ])
    db.commit()
    db.refresh(transfer)
    return transfer

@router.get("/{account_id}/entries", response_model=EntryPage)
def list_entries(
    account_id: int,
    limit: int = Query(20, ge=1, le=100),
    before_id: int | None = None,
    db: Session = Depends(get_db),
):
    if db.get(Account, account_id) is None:
        raise HTTPException(status_code=404, detail="Account not found")

    query = select(LedgerEntry).where(LedgerEntry.account_id == account_id)
    if before_id is not None:
        query = query.where(LedgerEntry.id < before_id)

    # Fetch one extra row to learn whether another page exists
    rows = db.scalars(query.order_by(LedgerEntry.id.desc()).limit(limit + 1)).all()
    has_more = len(rows) > limit
    items = rows[:limit]
    next_before_id = items[-1].id if has_more else None
    return {"items": items, "next_before_id": next_before_id}