from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class AccountCreate(BaseModel):
    owner_name: str = Field(min_length=1, max_length=100)


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner_name: str
    balance: int
    is_system: bool
    created_at: datetime

class TransferCreate(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: int = Field(gt=0)
    idempotency_key: str = Field(min_length=1, max_length=100)


class TransferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_account_id: int
    to_account_id: int
    amount: int
    idempotency_key: str
    created_at: datetime

class LedgerEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transfer_id: int
    account_id: int
    amount: int
    created_at: datetime


class EntryPage(BaseModel):
    items: list[LedgerEntryOut]
    next_before_id: int | None