"""seed bank account

Revision ID: a051d8e04a6a
Revises: 0df018b8526a
Create Date: 2026-12-19 23:49:02.399255

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a051d8e04a6a'
down_revision: Union[str, Sequence[str], None] = '0df018b8526a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "INSERT INTO accounts (owner_name, is_system) "
        "SELECT 'Bank', true WHERE NOT EXISTS (SELECT 1 FROM accounts WHERE is_system)"
    )


def downgrade() -> None:
    # Keep the bank account: deleting it could orphan ledger history.
    pass
