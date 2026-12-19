from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, LedgerEntry
from app.schemas import AccountCreate, AccountOut, EntryPage

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post("", response_model=AccountOut, status_code=201)
def create_account(payload: AccountCreate, db: Session = Depends(get_db)):
    account = Account(owner_name=payload.owner_name)
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


@router.get("/{account_id}", response_model=AccountOut)
def get_account(account_id: int, db: Session = Depends(get_db)):
    account = db.get(Account, account_id)
    if account is None:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.get("", response_model=list[AccountOut])
def list_accounts(db: Session = Depends(get_db)):
    return db.scalars(select(Account).order_by(Account.id)).all()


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