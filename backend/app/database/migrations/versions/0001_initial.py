"""initial schema

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contacts",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("phone_raw", sa.String(64), nullable=False),
        sa.Column("phone_e164", sa.String(20), nullable=True, unique=True),
        sa.Column("phone_valid", sa.Boolean, nullable=False),
        sa.Column("invalid_reason", sa.String(200), nullable=True),
        sa.Column("email", sa.String(300), nullable=False),
        sa.Column("company", sa.String(300), nullable=False),
        sa.Column("custom_field_1", sa.String(500), nullable=False),
        sa.Column("custom_field_2", sa.String(500), nullable=False),
        sa.Column("consent", sa.Boolean, nullable=False),
        sa.Column("consent_source", sa.String(200), nullable=True),
        sa.Column("consent_at", sa.DateTime, nullable=True),
        sa.Column("opted_out", sa.Boolean, nullable=False),
        sa.Column("selected", sa.Boolean, nullable=False),
        sa.Column("source", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_table(
        "templates",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False, unique=True),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_table(
        "campaigns",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("template_id", sa.Integer, sa.ForeignKey("templates.id", ondelete="SET NULL"), nullable=True),
        sa.Column("template_name", sa.String(200), nullable=False),
        sa.Column("template_body", sa.Text, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("interval_seconds", sa.Integer, nullable=False),
        sa.Column("halt_reason", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("approved_at", sa.DateTime, nullable=True),
        sa.Column("started_at", sa.DateTime, nullable=True),
        sa.Column("finished_at", sa.DateTime, nullable=True),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_campaigns_status", "campaigns", ["status"])
    op.create_table(
        "recipients",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("campaign_id", sa.Integer, sa.ForeignKey("campaigns.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", sa.Integer, sa.ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("contact_name", sa.String(200), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("message_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("skip_reason", sa.String(300), nullable=True),
        sa.Column("error_code", sa.String(48), nullable=True),
        sa.Column("error_detail", sa.String(500), nullable=True),
        sa.Column("safe_to_retry", sa.Boolean, nullable=False),
        sa.Column("retry_count", sa.Integer, nullable=False),
        sa.Column("ui_confirmation", sa.String(500), nullable=True),
        sa.Column("attempted_at", sa.DateTime, nullable=True),
        sa.Column("completed_at", sa.DateTime, nullable=True),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
        sa.UniqueConstraint("campaign_id", "phone", name="uq_recipient_campaign_phone"),
    )
    op.create_index("ix_recipient_campaign_status", "recipients", ["campaign_id", "status"])
    op.create_index("ix_recipients_message_hash", "recipients", ["message_hash"])
    op.create_table(
        "recipient_events",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("recipient_id", sa.Integer, sa.ForeignKey("recipients.id", ondelete="CASCADE"), nullable=False),
        sa.Column("campaign_id", sa.Integer, nullable=False),
        sa.Column("at", sa.DateTime, nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("detail", sa.String(500), nullable=True),
    )
    op.create_index("ix_recipient_events_recipient_id", "recipient_events", ["recipient_id"])
    op.create_index("ix_recipient_events_campaign_id", "recipient_events", ["campaign_id"])
    op.create_table(
        "app_settings",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("value", sa.String(500), nullable=False),
    )


def downgrade() -> None:
    for t in ("app_settings", "recipient_events", "recipients", "campaigns", "templates", "contacts"):
        op.drop_table(t)
