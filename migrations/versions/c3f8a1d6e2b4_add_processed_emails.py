"""add processed_emails and move lookback setting to mail.*

Revision ID: c3f8a1d6e2b4
Revises: b7d2e9f4c1a3
Create Date: 2026-12-30 00:00:00.000000

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3f8a1d6e2b4"
down_revision: Union[str, Sequence[str], None] = "b7d2e9f4c1a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "processed_emails",
        sa.Column("message_key", sa.String(length=1000), primary_key=True),
        sa.Column("processed_at", sa.DateTime(), nullable=False),
    )
    op.execute("UPDATE config SET key = 'mail.lookback_days' WHERE key = 'gmail.lookback_days'")


def downgrade() -> None:
    op.execute("UPDATE config SET key = 'gmail.lookback_days' WHERE key = 'mail.lookback_days'")
    op.drop_table("processed_emails")
