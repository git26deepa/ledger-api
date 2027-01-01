"""block truncate on ledger_entries

Revision ID: b7e2c91d4f05
Revises: a61f4d90197b
"""
from typing import Sequence, Union

from alembic import op

revision: str = "b7e2c91d4f05"
down_revision: Union[str, None] = "a61f4d90197b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TRIGGER ledger_entries_no_truncate
        BEFORE TRUNCATE ON ledger_entries
        FOR EACH STATEMENT EXECUTE FUNCTION forbid_ledger_entry_changes();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER ledger_entries_no_truncate ON ledger_entries")
