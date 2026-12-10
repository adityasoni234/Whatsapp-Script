"""optional image attachment on templates and campaigns

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("templates", sa.Column("image_file", sa.String(80), nullable=True))
    op.add_column("campaigns", sa.Column("image_file", sa.String(80), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("campaigns") as b:
        b.drop_column("image_file")
    with op.batch_alter_table("templates") as b:
        b.drop_column("image_file")
