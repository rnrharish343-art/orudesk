from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_business_membership
from app.models.business_member import BusinessMember
from app.models.inventory import Inventory
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.product import Product, ProductVariant
from app.schemas.inventory import (
    InventoryAdjustmentResponse,
    InventoryListResponse,
    InventoryResponse,
    InventoryUpdate,
    StockAdjustmentCreate,
    StockAdjustmentResponse,
    MAX_INVENTORY_QUANTITY,
)


router = APIRouter(
    prefix="/businesses/{business_id}/inventory",
    tags=["inventory"],
)


def _inventory_response(inventory: Inventory) -> InventoryResponse:
    return InventoryResponse(
        id=inventory.id,
        variant_id=inventory.variant_id,
        quantity=inventory.quantity,
        low_stock_threshold=inventory.low_stock_threshold,
        updated_at=inventory.updated_at,
        is_low_stock=inventory.quantity <= inventory.low_stock_threshold,
    )


def _adjustment_response(
    adjustment: InventoryAdjustment,
) -> InventoryAdjustmentResponse:
    return InventoryAdjustmentResponse(
        id=adjustment.id,
        inventory_id=adjustment.inventory_id,
        quantity_before=adjustment.quantity_before,
        quantity_after=adjustment.quantity_after,
        quantity_delta=adjustment.quantity_delta,
        reason=adjustment.reason,
        adjusted_by=adjustment.adjusted_by,
        created_at=adjustment.created_at,
    )


def _get_business_variant(
    db: Session,
    business_id: UUID,
    variant_id: UUID,
    *,
    lock: bool = False,
) -> ProductVariant | None:
    statement = (
        select(ProductVariant)
        .join(Product, ProductVariant.product_id == Product.id)
        .where(
            Product.business_id == business_id,
            ProductVariant.id == variant_id,
        )
    )
    if lock:
        statement = statement.with_for_update(of=ProductVariant)
    return db.scalar(statement)


def _get_variant_inventory(
    db: Session,
    variant_id: UUID,
    *,
    lock: bool = False,
) -> Inventory | None:
    statement = select(Inventory).where(Inventory.variant_id == variant_id)
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def _database_error(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=detail,
    )


def _new_adjustment(
    *,
    inventory_id: UUID,
    quantity_before: int,
    quantity_after: int,
    reason: str,
    adjusted_by: UUID,
) -> InventoryAdjustment:
    return InventoryAdjustment(
        inventory_id=inventory_id,
        quantity_before=quantity_before,
        quantity_after=quantity_after,
        quantity_delta=quantity_after - quantity_before,
        reason=reason,
        adjusted_by=adjusted_by,
    )


@router.get("", response_model=InventoryListResponse)
def list_inventory(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> InventoryListResponse:
    base_statement = (
        select(Inventory)
        .join(ProductVariant, Inventory.variant_id == ProductVariant.id)
        .join(Product, ProductVariant.product_id == Product.id)
        .where(Product.business_id == membership.business_id)
    )
    count_statement = select(func.count()).select_from(
        base_statement.with_only_columns(Inventory.id)
        .order_by(None)
        .subquery()
    )
    statement = (
        base_statement
        .order_by(Inventory.updated_at, Inventory.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    try:
        total = db.scalar(count_statement)
        inventory_items = db.scalars(statement).all()
    except SQLAlchemyError as error:
        raise _database_error("Unable to retrieve inventory") from error

    return InventoryListResponse(
        items=[_inventory_response(item) for item in inventory_items],
        page=page,
        page_size=page_size,
        total=total or 0,
    )


@router.get("/{variant_id}", response_model=InventoryResponse)
def get_variant_inventory(
    variant_id: UUID,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> InventoryResponse:
    try:
        variant = _get_business_variant(
            db,
            membership.business_id,
            variant_id,
        )
        if variant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant not found",
            )

        inventory = _get_variant_inventory(db, variant.id)
    except SQLAlchemyError as error:
        raise _database_error("Unable to retrieve inventory") from error

    if inventory is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Inventory not found",
        )

    return _inventory_response(inventory)


@router.patch("/{variant_id}", response_model=InventoryResponse)
def update_variant_inventory(
    variant_id: UUID,
    inventory_data: InventoryUpdate,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> InventoryResponse:
    try:
        variant = _get_business_variant(
            db,
            membership.business_id,
            variant_id,
            lock=True,
        )
        if variant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant not found",
            )

        inventory = _get_variant_inventory(db, variant.id, lock=True)
        if inventory is None:
            inventory = Inventory(
                variant_id=variant.id,
                quantity=inventory_data.quantity or 0,
            )
            if inventory_data.low_stock_threshold is not None:
                inventory.low_stock_threshold = inventory_data.low_stock_threshold
            db.add(inventory)
            db.flush()
            quantity_before = 0
        else:
            quantity_before = inventory.quantity
            if inventory_data.quantity is not None:
                inventory.quantity = inventory_data.quantity
            if inventory_data.low_stock_threshold is not None:
                inventory.low_stock_threshold = inventory_data.low_stock_threshold

        quantity_after = inventory.quantity
        adjustment = None
        if quantity_after != quantity_before:
            adjustment = _new_adjustment(
                inventory_id=inventory.id,
                quantity_before=quantity_before,
                quantity_after=quantity_after,
                reason="Quantity set via inventory update",
                adjusted_by=membership.user_id,
            )
            db.add(adjustment)

        db.flush()
        db.refresh(inventory)
        if adjustment is not None:
            db.refresh(adjustment)
        response = _inventory_response(inventory)
        db.commit()
        return response
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to update inventory") from error


@router.post(
    "/{variant_id}/adjustments",
    response_model=StockAdjustmentResponse,
    status_code=status.HTTP_201_CREATED,
)
def adjust_variant_stock(
    variant_id: UUID,
    adjustment_data: StockAdjustmentCreate,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> StockAdjustmentResponse:
    try:
        variant = _get_business_variant(
            db,
            membership.business_id,
            variant_id,
            lock=True,
        )
        if variant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant not found",
            )

        inventory = _get_variant_inventory(db, variant.id, lock=True)
        quantity_before = inventory.quantity if inventory is not None else 0
        quantity_after = quantity_before + adjustment_data.quantity_delta
        if quantity_after < 0:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Adjustment would result in negative inventory",
            )
        if quantity_after > MAX_INVENTORY_QUANTITY:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Adjustment exceeds the supported inventory quantity",
            )

        if inventory is None:
            inventory = Inventory(
                variant_id=variant.id,
                quantity=quantity_after,
            )
            db.add(inventory)
            db.flush()
        else:
            inventory.quantity = quantity_after

        adjustment = _new_adjustment(
            inventory_id=inventory.id,
            quantity_before=quantity_before,
            quantity_after=quantity_after,
            reason=adjustment_data.reason,
            adjusted_by=membership.user_id,
        )
        db.add(adjustment)
        db.flush()
        db.refresh(inventory)
        db.refresh(adjustment)
        response = StockAdjustmentResponse(
            inventory=_inventory_response(inventory),
            adjustment=_adjustment_response(adjustment),
        )
        db.commit()
        return response
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to adjust inventory") from error


@router.get(
    "/{variant_id}/adjustments",
    response_model=list[InventoryAdjustmentResponse],
)
def list_variant_adjustments(
    variant_id: UUID,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> list[InventoryAdjustmentResponse]:
    try:
        variant = _get_business_variant(
            db,
            membership.business_id,
            variant_id,
        )
        if variant is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product variant not found",
            )

        inventory = _get_variant_inventory(db, variant.id)
        if inventory is None:
            return []

        statement = (
            select(InventoryAdjustment)
            .join(
                Inventory,
                InventoryAdjustment.inventory_id == Inventory.id,
            )
            .join(
                ProductVariant,
                Inventory.variant_id == ProductVariant.id,
            )
            .join(Product, ProductVariant.product_id == Product.id)
            .where(
                InventoryAdjustment.inventory_id == inventory.id,
                ProductVariant.id == variant.id,
                Product.business_id == membership.business_id,
            )
            .order_by(
                InventoryAdjustment.created_at.desc(),
                InventoryAdjustment.id.desc(),
            )
        )
        adjustments = db.scalars(statement).all()
    except SQLAlchemyError as error:
        raise _database_error("Unable to retrieve inventory adjustments") from error

    return [_adjustment_response(item) for item in adjustments]
