from datetime import datetime
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


MAX_INVENTORY_QUANTITY = 2_147_483_647
MIN_INVENTORY_DELTA = -2_147_483_648


class InventoryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int | None = Field(
        default=None,
        strict=True,
        ge=0,
        le=MAX_INVENTORY_QUANTITY,
    )
    low_stock_threshold: int | None = Field(
        default=None,
        strict=True,
        ge=0,
        le=MAX_INVENTORY_QUANTITY,
    )

    @field_validator("quantity", "low_stock_threshold")
    @classmethod
    def reject_null_values(cls, value: int | None) -> int:
        if value is None:
            raise ValueError("must not be null")
        return value

    @model_validator(mode="after")
    def require_an_update(self) -> "InventoryUpdate":
        if not self.model_fields_set:
            raise ValueError("at least one inventory field must be provided")
        return self


class StockAdjustmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity_delta: int = Field(
        strict=True,
        ge=MIN_INVENTORY_DELTA,
        le=MAX_INVENTORY_QUANTITY,
    )
    reason: str = Field(min_length=1, max_length=255)

    @field_validator("quantity_delta")
    @classmethod
    def reject_zero_delta(cls, value: int) -> int:
        if value == 0:
            raise ValueError("quantity_delta must not be zero")
        return value

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("reason must not be empty")
        return value


class InventoryResponse(BaseModel):
    id: UUID
    variant_id: UUID
    quantity: int
    low_stock_threshold: int
    updated_at: datetime
    is_low_stock: bool


class InventoryListResponse(BaseModel):
    items: list[InventoryResponse]
    page: int
    page_size: int
    total: int


class InventoryAdjustmentResponse(BaseModel):
    id: UUID
    inventory_id: UUID
    quantity_before: int
    quantity_after: int
    quantity_delta: int
    reason: str
    adjusted_by: UUID
    created_at: datetime


class StockAdjustmentResponse(BaseModel):
    inventory: InventoryResponse
    adjustment: InventoryAdjustmentResponse
