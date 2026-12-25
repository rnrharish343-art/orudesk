"""add inventory adjustment history

Revision ID: b59ce6cf8321
Revises: 36470f2f1a8f
Create Date: 2026-12-24 01:26:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "b59ce6cf8321"
down_revision: Union[str, Sequence[str], None] = "36470f2f1a8f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "inventory_adjustments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("inventory_id", sa.Uuid(), nullable=False),
        sa.Column("quantity_before", sa.Integer(), nullable=False),
        sa.Column("quantity_after", sa.Integer(), nullable=False),
        sa.Column("quantity_delta", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.Column("adjusted_by", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "quantity_before >= 0",
            name=op.f("ck_inventory_adjustments_quantity_before_non_negative"),
        ),
        sa.CheckConstraint(
            "quantity_after >= 0",
            name=op.f("ck_inventory_adjustments_quantity_after_non_negative"),
        ),
        sa.CheckConstraint(
            "quantity_delta != 0",
            name=op.f("ck_inventory_adjustments_quantity_delta_non_zero"),
        ),
        sa.CheckConstraint(
            "quantity_after = quantity_before + quantity_delta",
            name=op.f("ck_inventory_adjustments_quantity_matches_adjustment"),
        ),
        sa.ForeignKeyConstraint(
            ["inventory_id"],
            ["public.inventory.id"],
            name=op.f(
                "fk_inventory_adjustments_inventory_id_inventory"
            ),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "id",
            name=op.f("pk_inventory_adjustments"),
        ),
        schema="public",
    )
    op.create_index(
        "ix_inventory_adjustments_inventory_id_created_at",
        "inventory_adjustments",
        ["inventory_id", "created_at"],
        unique=False,
        schema="public",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_inventory_adjustments_inventory_id_created_at",
        table_name="inventory_adjustments",
        schema="public",
    )
    op.drop_table("inventory_adjustments", schema="public")
