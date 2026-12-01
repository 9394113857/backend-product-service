"""add durable stock operation idempotency ledger

Revision ID: c91f2a6d4b10
Revises: 07894704f59b
Create Date: 2026-11-30
"""
from alembic import op
import sqlalchemy as sa

revision = "c91f2a6d4b10"
down_revision = "07894704f59b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "stock_operations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("operation_id", sa.String(length=160), nullable=False),
        sa.Column("operation_type", sa.String(length=20), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("operation_id")
    )
    op.create_index("ix_stock_operations_operation_id", "stock_operations", ["operation_id"], unique=True)


def downgrade():
    op.drop_index("ix_stock_operations_operation_id", table_name="stock_operations")
    op.drop_table("stock_operations")
