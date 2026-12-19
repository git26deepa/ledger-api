from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import Account, LedgerEntry, User
from app.schemas import AccountCreate, AccountOut, DepositCreate, EntryPage, TransferOut
from app.services import IdempotencyConflictError, execute_transfer

router = APIRouter(prefix="/accounts", tags=["accounts"])


def get_owned_account(db: Session, account_id: int, user: User) -> Account:
    """Return the account only if it belongs to this user. Otherwise act as if it doesn't exist."""
    account = db.get(Account, account_id)
    if account is None or account.user_id != user.id:
        raise HTTPException(status_code=404, detail="Account not found")
    return account


@router.post("", response_model=AccountOut, status_code=201)
def create_account(
    payload: AccountCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    account = Account(owner_name=payload.owner_name, user_id=current_user.id)
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


@router.get("", response_model=list[AccountOut])
def list_accounts(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    query = select(Account).where(Account.user_id == current_user.id).order_by(Account.id)
    return db.scalars(query).all()


@router.get("/{account_id}", response_model=AccountOut)
def get_account(
    account_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return get_owned_account(db, account_id, current_user)


@router.get("/{account_id}/entries", response_model=EntryPage)
def list_entries(
    account_id: int,
    limit: int = Query(20, ge=1, le=100),
    before_id: int | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    get_owned_account(db, account_id, current_user)

    query = select(LedgerEntry).where(LedgerEntry.account_id == account_id)
    if before_id is not None:
        query = query.where(LedgerEntry.id < before_id)

    # Fetch one extra row to learn whether another page exists
    rows = db.scalars(query.order_by(LedgerEntry.id.desc()).limit(limit + 1)).all()
    has_more = len(rows) > limit
    items = rows[:limit]
    next_before_id = items[-1].id if has_more else None
    return {"items": items, "next_before_id": next_before_id}


@router.post("/{account_id}/deposit", response_model=TransferOut, status_code=201)
def deposit(
    account_id: int,
    payload: DepositCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """DEMO ONLY: moves play money from the Bank into your own account."""
    account = get_owned_account(db, account_id, current_user)
    bank = db.scalar(
        select(Account).where(Account.is_system.is_(True)).order_by(Account.id)
    )
    if bank is None:
        raise HTTPException(status_code=503, detail="Bank account is not set up")
    try:
        return execute_transfer(
            db,
            bank.id,
            account.id,
            payload.amount,
            f"{current_user.id}:deposit:{payload.idempotency_key}",
        )
    except IdempotencyConflictError:
        raise HTTPException(
            status_code=409,
            detail="Idempotency key was already used with different details",
        )