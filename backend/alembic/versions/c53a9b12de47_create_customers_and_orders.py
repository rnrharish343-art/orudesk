"""create customers and orders

Revision ID: c53a9b12de47
Revises: b59ce6cf8321
Create Date: 2026-12-24 01:51:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c53a9b12de47"
down_revision: Union[str, Sequence[str], None] = "b59ce6cf8321"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["public.businesses.id"],
            name=op.f("fk_customers_business_id_businesses"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_customers")),
        sa.UniqueConstraint(
            "business_id",
            "id",
            name="uq_customers_business_id_id",
        ),
        sa.UniqueConstraint(
            "business_id",
            "phone",
            name="uq_customers_business_id_phone",
        ),
        schema="public",
    )
    op.create_index(
        "ix_customers_business_id_name",
        "customers",
        ["business_id", "name"],
        unique=False,
        schema="public",
    )

    op.create_table(
        "orders",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("business_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=True),
        sa.Column("order_number", sa.String(length=50), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("customer_name", sa.String(length=255), nullable=False),
        sa.Column("customer_phone", sa.String(length=50), nullable=True),
        sa.Column(
            "subtotal",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "total",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0.00"),
            nullable=False,
        ),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'INR'"),
            nullable=False,
        ),
        sa.Column("payment_method", sa.String(length=20), nullable=False),
        sa.Column(
            "payment_status",
            sa.String(length=20),
            server_default=sa.text("'unpaid'"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("fulfillment_type", sa.String(length=50), nullable=True),
        sa.Column("delivery_address", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'processing', 'completed', "
            "'cancelled', 'rejected')",
            name=op.f("ck_orders_status_allowed"),
        ),
        sa.CheckConstraint(
            "payment_method IN ('cash', 'upi', 'other')",
            name=op.f("ck_orders_payment_method_allowed"),
        ),
        sa.CheckConstraint(
            "payment_status IN ('unpaid', 'paid', 'refunded')",
            name=op.f("ck_orders_payment_status_allowed"),
        ),
        sa.CheckConstraint(
            "currency = 'INR'",
            name=op.f("ck_orders_currency_inr"),
        ),
        sa.CheckConstraint(
            "subtotal >= 0",
            name=op.f("ck_orders_subtotal_non_negative"),
        ),
        sa.CheckConstraint(
            "total >= 0",
            name=op.f("ck_orders_total_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["business_id"],
            ["public.businesses.id"],
            name=op.f("fk_orders_business_id_businesses"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["customer_id"],
            ["public.customers.id"],
            name=op.f("fk_orders_customer_id_customers"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["business_id", "customer_id"],
            ["public.customers.business_id", "public.customers.id"],
            name="fk_orders_business_customer",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_orders")),
        sa.UniqueConstraint(
            "business_id",
            "order_number",
            name="uq_orders_business_id_order_number",
        ),
        schema="public",
    )
    op.create_index(
        "ix_orders_business_id_created_at",
        "orders",
        ["business_id", "created_at"],
        unique=False,
        schema="public",
    )
    op.create_index(
        "ix_orders_business_id_status_created_at",
        "orders",
        ["business_id", "status", "created_at"],
        unique=False,
        schema="public",
    )
    op.create_index(
        "ix_orders_customer_id",
        "orders",
        ["customer_id"],
        unique=False,
        schema="public",
    )

    op.create_table(
        "order_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=True),
        sa.Column("product_name", sa.String(length=255), nullable=False),
        sa.Column("variant_name", sa.String(length=150), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("line_total", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.CheckConstraint(
            "quantity > 0",
            name=op.f("ck_order_items_quantity_positive"),
        ),
        sa.CheckConstraint(
            "unit_price >= 0",
            name=op.f("ck_order_items_unit_price_non_negative"),
        ),
        sa.CheckConstraint(
            "line_total >= 0",
            name=op.f("ck_order_items_line_total_non_negative"),
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["public.orders.id"],
            name=op.f("fk_order_items_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["variant_id"],
            ["public.product_variants.id"],
            name=op.f("fk_order_items_variant_id_product_variants"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_items")),
        schema="public",
    )
    op.create_index(
        "ix_order_items_order_id",
        "order_items",
        ["order_id"],
        unique=False,
        schema="public",
    )
    op.create_index(
        "ix_order_items_variant_id",
        "order_items",
        ["variant_id"],
        unique=False,
        schema="public",
    )

    op.add_column(
        "inventory_adjustments",
        sa.Column("order_id", sa.Uuid(), nullable=True),
        schema="public",
    )
    op.create_foreign_key(
        op.f("fk_inventory_adjustments_order_id_orders"),
        "inventory_adjustments",
        "orders",
        ["order_id"],
        ["id"],
        source_schema="public",
        referent_schema="public",
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_inventory_adjustments_order_id",
        "inventory_adjustments",
        ["order_id"],
        unique=False,
        schema="public",
    )


def downgrade() -> None:
    op.drop_index(
        "ix_inventory_adjustments_order_id",
        table_name="inventory_adjustments",
        schema="public",
    )
    op.drop_constraint(
        op.f("fk_inventory_adjustments_order_id_orders"),
        "inventory_adjustments",
        type_="foreignkey",
        schema="public",
    )
    op.drop_column("inventory_adjustments", "order_id", schema="public")

    op.drop_index(
        "ix_order_items_variant_id",
        table_name="order_items",
        schema="public",
    )
    op.drop_index(
        "ix_order_items_order_id",
        table_name="order_items",
        schema="public",
    )
    op.drop_table("order_items", schema="public")

    op.drop_index(
        "ix_orders_customer_id",
        table_name="orders",
        schema="public",
    )
    op.drop_index(
        "ix_orders_business_id_status_created_at",
        table_name="orders",
        schema="public",
    )
    op.drop_index(
        "ix_orders_business_id_created_at",
        table_name="orders",
        schema="public",
    )
    op.drop_table("orders", schema="public")

    op.drop_index(
        "ix_customers_business_id_name",
        table_name="customers",
        schema="public",
    )
    op.drop_table("customers", schema="public")
