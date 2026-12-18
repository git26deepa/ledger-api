from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, LedgerEntry, Transfer
from app.schemas import TransferCreate, TransferOut

router = APIRouter(prefix="/transfers", tags=["transfers"])


@router.post("", response_model=TransferOut, status_code=201)
def create_transfer(payload: TransferCreate, db: Session = Depends(get_db)):
    if payload.from_account_id == payload.to_account_id:
        raise HTTPException(status_code=400, detail="Cannot transfer to the same account")

    sender = db.get(Account, payload.from_account_id)
    receiver = db.get(Account, payload.to_account_id)
    if sender is None or receiver is None:
        raise HTTPException(status_code=404, detail="Account not found")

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
    db.flush()  # sends the INSERT now, so transfer.id exists (not permanent yet)

    db.add_all([
        LedgerEntry(transfer_id=transfer.id, account_id=sender.id, amount=-payload.amount),
        LedgerEntry(transfer_id=transfer.id, account_id=receiver.id, amount=payload.amount),
    ])
    db.commit()  # everything is saved together, or nothing is
    db.refresh(transfer)
    return transfer