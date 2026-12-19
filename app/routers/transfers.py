from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import TransferCreate, TransferOut
from app.services import (
    AccountNotFoundError,
    IdempotencyConflictError,
    InsufficientFundsError,
    SameAccountError,
    execute_transfer,
)

router = APIRouter(prefix="/transfers", tags=["transfers"])


@router.post("", response_model=TransferOut, status_code=201)
def create_transfer(payload: TransferCreate, db: Session = Depends(get_db)):
    try:
        return execute_transfer(
            db,
            payload.from_account_id,
            payload.to_account_id,
            payload.amount,
            payload.idempotency_key,
        )
    except SameAccountError:
        raise HTTPException(status_code=400, detail="Cannot transfer to the same account")
    except AccountNotFoundError:
        raise HTTPException(status_code=404, detail="Account not found")
    except InsufficientFundsError:
        raise HTTPException(status_code=422, detail="Insufficient funds")
    except IdempotencyConflictError:
        raise HTTPException(
            status_code=409,
            detail="Idempotency key was already used with different details",
        )