"""personal cards keyed by mobile number

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cards",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("phone_e164", sa.String(20), nullable=False, unique=True, index=True),
        sa.Column("file", sa.String(80), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("original_name", sa.String(300), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )
    op.add_column("campaigns", sa.Column("cards_mode", sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column("recipients", sa.Column("card_file", sa.String(80), nullable=True))
    op.add_column("recipients", sa.Column("card_sha256", sa.String(64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("recipients") as b:
        b.drop_column("card_sha256")
        b.drop_column("card_file")
    with op.batch_alter_table("campaigns") as b:
        b.drop_column("cards_mode")
    op.drop_table("cards")
