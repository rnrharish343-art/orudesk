from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


OrderStatus = Literal[
    "pending",
    "confirmed",
    "processing",
    "completed",
    "cancelled",
    "rejected",
]
PaymentMethod = Literal["cash", "upi", "other"]
PaymentStatus = Literal["unpaid", "paid", "refunded"]

_MAX_ORDER_QUANTITY = 2_147_483_647


def _strip_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


class OrderItemCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variant_id: UUID = Field(
        description="Product variant to order; its price is loaded by the backend.",
    )
    quantity: int = Field(
        strict=True,
        gt=0,
        le=_MAX_ORDER_QUANTITY,
        description="Positive quantity to order.",
    )


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    variant_id: UUID | None
    product_name: str
    variant_name: str
    quantity: int
    unit_price: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=2)
    line_total: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=2)


class OrderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: UUID | None = Field(
        default=None,
        description="Registered customer ID; omit for a guest order.",
    )
    customer_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Required for a guest order; registered customer details come from the backend.",
    )
    customer_phone: str | None = Field(
        default=None,
        max_length=50,
        description="Optional guest phone; registered customer details come from the backend.",
    )
    items: list[OrderItemCreate] = Field(
        min_length=1,
        description="One or more distinct product variants and quantities.",
    )
    payment_method: PaymentMethod = Field(
        description="Payment method accepted by the database: cash, upi, or other.",
    )
    notes: str | None = Field(
        default=None,
        description="Optional order notes.",
    )
    fulfillment_type: str | None = Field(
        default=None,
        max_length=50,
        description="Optional fulfillment method.",
    )
    delivery_address: str | None = Field(
        default=None,
        description="Optional delivery address.",
    )

    @field_validator("customer_name")
    @classmethod
    def strip_customer_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("customer_phone", "notes", "fulfillment_type", "delivery_address")
    @classmethod
    def strip_optional_fields(cls, value: str | None) -> str | None:
        return _strip_optional_text(value)

    @model_validator(mode="after")
    def validate_customer_and_items(self) -> "OrderCreate":
        if self.customer_id is None and self.customer_name is None:
            raise ValueError("customer_name is required for guest orders")
        if self.customer_id is not None and (
            self.customer_name is not None or self.customer_phone is not None
        ):
            raise ValueError(
                "customer_name and customer_phone must be omitted for registered customers"
            )

        variant_ids = [item.variant_id for item in self.items]
        if len(variant_ids) != len(set(variant_ids)):
            raise ValueError("each variant may appear only once")
        return self


class OrderResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    id: UUID
    business_id: UUID
    customer_id: UUID | None
    order_number: str
    status: OrderStatus
    customer_name: str
    customer_phone: str | None
    subtotal: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=2)
    total: Decimal = Field(ge=Decimal("0"), max_digits=12, decimal_places=2)
    currency: Literal["INR"]
    payment_method: PaymentMethod
    payment_status: PaymentStatus
    notes: str | None
    fulfillment_type: str | None
    delivery_address: str | None
    created_at: datetime
    updated_at: datetime
    confirmed_at: datetime | None
    cancelled_at: datetime | None
    items: list[OrderItemResponse]


class OrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: OrderStatus = Field(
        description="Requested target status; transition authorization is handled by the service.",
    )
