from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.order import Order


class InventoryAdjustment(Base):
    __tablename__ = "inventory_adjustments"
    __table_args__ = (
        CheckConstraint(
            "quantity_before >= 0",
            name="quantity_before_non_negative",
        ),
        CheckConstraint(
            "quantity_after >= 0",
            name="quantity_after_non_negative",
        ),
        CheckConstraint(
            "quantity_delta != 0",
            name="quantity_delta_non_zero",
        ),
        CheckConstraint(
            "quantity_after = quantity_before + quantity_delta",
            name="quantity_matches_adjustment",
        ),
        Index(
            "ix_inventory_adjustments_inventory_id_created_at",
            "inventory_id",
            "created_at",
        ),
        Index("ix_inventory_adjustments_order_id", "order_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    inventory_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("public.inventory.id", ondelete="CASCADE"),
        nullable=False,
    )
    order_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("public.orders.id", ondelete="SET NULL"),
        nullable=True,
    )
    quantity_before: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_after: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    adjusted_by: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    order: Mapped[Order | None] = relationship(
        "Order",
        back_populates="inventory_adjustments",
        passive_deletes="all",
    )
