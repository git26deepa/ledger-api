from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import Account, User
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
def create_transfer(
    payload: TransferCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # You can only send money out of an account you own
    sender = db.get(Account, payload.from_account_id)
    if sender is None or sender.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Account not found")

    try:
        return execute_transfer(
            db,
            payload.from_account_id,
            payload.to_account_id,
            payload.amount,
            f"{current_user.id}:{payload.idempotency_key}",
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