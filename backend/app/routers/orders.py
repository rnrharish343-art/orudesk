from decimal import Decimal, InvalidOperation
from http import HTTPStatus
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import BusinessRole, get_business_membership, require_roles
from app.models.business_member import BusinessMember
from app.models.customer import Customer
from app.models.inventory import Inventory
from app.models.inventory_adjustment import InventoryAdjustment
from app.models.order import Order, OrderItem
from app.models.product import Product, ProductVariant
from app.schemas.inventory import MAX_INVENTORY_QUANTITY
from app.schemas.order import OrderCreate, OrderResponse


router = APIRouter(
    prefix="/businesses/{business_id}/orders",
    tags=["orders"],
)

_MAX_ORDER_AMOUNT = Decimal("9999999999.99")
_CURRENCY_QUANTUM = Decimal("0.01")


def _database_error(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=detail,
    )


def _validate_order_amount(amount: Decimal, field_name: str) -> None:
    if not amount.is_finite() or amount < 0 or amount > _MAX_ORDER_AMOUNT:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=f"{field_name} exceeds the supported monetary range",
        )

    try:
        has_supported_precision = amount.quantize(_CURRENCY_QUANTUM) == amount
    except InvalidOperation:
        has_supported_precision = False
    if not has_supported_precision:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
            detail=f"{field_name} exceeds the supported monetary precision",
        )


@router.post(
    "",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_order(
    order_data: OrderCreate,
    membership: BusinessMember = Depends(
        require_roles(BusinessRole.OWNER, BusinessRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> OrderResponse:
    try:
        customer = None
        if order_data.customer_id is not None:
            customer = db.scalar(
                _order_customer_lock_statement(
                    membership.business_id,
                    order_data.customer_id,
                )
            )
            if customer is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Customer not found",
                )

        variant_ids = [item.variant_id for item in order_data.items]
        db.scalars(
            _order_product_lock_statement(
                membership.business_id,
                variant_ids,
            )
        ).all()
        variant_rows = db.execute(
            select(ProductVariant, Product)
            .join(Product, ProductVariant.product_id == Product.id)
            .where(
                Product.business_id == membership.business_id,
                ProductVariant.id.in_(variant_ids),
            )
        ).all()
        variants_by_id = {
            variant.id: (variant, product)
            for variant, product in variant_rows
        }
        if len(variants_by_id) != len(order_data.items) or any(
            not product.is_active for _, product in variants_by_id.values()
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="One or more product variants are unavailable",
            )

        if customer is None:
            if order_data.customer_name is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="customer_name is required for guest orders",
                )
            customer_name = order_data.customer_name
            customer_phone = order_data.customer_phone
        else:
            customer_name = customer.name
            customer_phone = customer.phone

        subtotal = Decimal("0.00")
        order_items = []
        for requested_item in order_data.items:
            variant, product = variants_by_id[requested_item.variant_id]
            _validate_order_amount(variant.price, "Unit price")
            line_total = variant.price * requested_item.quantity
            _validate_order_amount(line_total, "Line total")
            subtotal += line_total
            _validate_order_amount(subtotal, "Subtotal")
            order_items.append(
                OrderItem(
                    variant_id=variant.id,
                    product_name=product.name,
                    variant_name=variant.name,
                    quantity=requested_item.quantity,
                    unit_price=variant.price,
                    line_total=line_total,
                )
            )

        total = subtotal
        _validate_order_amount(total, "Total")
        order = Order(
            business_id=membership.business_id,
            customer_id=customer.id if customer is not None else None,
            order_number=f"ORD-{uuid4().hex.upper()}",
            status="pending",
            customer_name=customer_name,
            customer_phone=customer_phone,
            subtotal=subtotal,
            total=total,
            currency="INR",
            payment_method=order_data.payment_method,
            payment_status="unpaid",
            notes=order_data.notes,
            fulfillment_type=order_data.fulfillment_type,
            delivery_address=order_data.delivery_address,
            items=order_items,
        )
        db.add(order)
        db.flush()
        db.refresh(order)
        response = OrderResponse.model_validate(order)
        db.commit()
        return response
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to create order") from error


def _order_customer_lock_statement(
    business_id: UUID,
    customer_id: UUID,
):
    return (
        select(Customer)
        .where(
            Customer.business_id == business_id,
            Customer.id == customer_id,
        )
        .with_for_update(of=Customer)
    )


def _order_product_lock_statement(
    business_id: UUID,
    variant_ids: list[UUID],
):
    product_ids = select(ProductVariant.product_id).where(
        ProductVariant.id.in_(variant_ids)
    )
    return (
        select(Product)
        .where(
            Product.business_id == business_id,
            Product.id.in_(product_ids),
        )
        .order_by(Product.id)
        .with_for_update(of=Product)
    )


def _order_confirmation_lock_statement(
    business_id: UUID,
    order_id: UUID,
):
    return (
        select(Order)
        .where(
            Order.business_id == business_id,
            Order.id == order_id,
        )
        .with_for_update(of=Order)
    )


def _variant_confirmation_lock_statement(
    business_id: UUID,
    variant_ids: list[UUID],
):
    return (
        select(ProductVariant)
        .join(Product, ProductVariant.product_id == Product.id)
        .where(
            Product.business_id == business_id,
            ProductVariant.id.in_(variant_ids),
        )
        .order_by(ProductVariant.id)
        .with_for_update(of=ProductVariant)
    )


def _inventory_confirmation_lock_statement(variant_ids: list[UUID]):
    return (
        select(Inventory)
        .where(Inventory.variant_id.in_(variant_ids))
        .order_by(Inventory.variant_id)
        .with_for_update(of=Inventory)
    )


@router.patch(
    "/{order_id}/confirm",
    response_model=OrderResponse,
)
def confirm_order(
    order_id: UUID,
    membership: BusinessMember = Depends(
        require_roles(BusinessRole.OWNER, BusinessRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> OrderResponse:
    try:
        order = db.scalar(
            _order_confirmation_lock_statement(
                membership.business_id,
                order_id,
            )
        )
        if order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order not found",
            )
        if order.status != "pending":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Only pending orders can be confirmed",
            )

        order_items = db.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.variant_id, OrderItem.id)
        ).all()
        if not order_items:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Order has no confirmable items",
            )

        required_quantities: dict[UUID, int] = {}
        for item in order_items:
            if item.variant_id is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An order item variant is no longer available",
                )
            required_quantities[item.variant_id] = (
                required_quantities.get(item.variant_id, 0) + item.quantity
            )

        variant_ids = sorted(required_quantities)
        variants = db.scalars(
            _variant_confirmation_lock_statement(
                membership.business_id,
                variant_ids,
            )
        ).all()
        if len(variants) != len(variant_ids):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An order item variant is no longer available",
            )

        inventory_rows = db.scalars(
            _inventory_confirmation_lock_statement(variant_ids)
        ).all()
        inventories_by_variant = {
            inventory.variant_id: inventory for inventory in inventory_rows
        }

        for variant_id in variant_ids:
            inventory = inventories_by_variant.get(variant_id)
            available_quantity = inventory.quantity if inventory is not None else 0
            if available_quantity < required_quantities[variant_id]:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Insufficient inventory for one or more order items",
                )

        for item in order_items:
            if item.variant_id is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An order item variant is no longer available",
                )
            inventory = inventories_by_variant[item.variant_id]
            quantity_before = inventory.quantity
            quantity_after = quantity_before - item.quantity
            inventory.quantity = quantity_after
            db.add(
                InventoryAdjustment(
                    inventory_id=inventory.id,
                    order_id=order.id,
                    quantity_before=quantity_before,
                    quantity_after=quantity_after,
                    quantity_delta=quantity_after - quantity_before,
                    reason="Order confirmation",
                    adjusted_by=membership.user_id,
                )
            )

        order.status = "confirmed"
        order.confirmed_at = func.now()
        db.flush()
        db.refresh(order)
        response = OrderResponse.model_validate(order)
        db.commit()
        return response
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to confirm order") from error


@router.patch(
    "/{order_id}/cancel",
    response_model=OrderResponse,
)
def cancel_order(
    order_id: UUID,
    membership: BusinessMember = Depends(
        require_roles(BusinessRole.OWNER, BusinessRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> OrderResponse:
    try:
        order = db.scalar(
            _order_confirmation_lock_statement(
                membership.business_id,
                order_id,
            )
        )
        if order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Order not found",
            )
        if order.status not in {"pending", "confirmed", "processing"}:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This order cannot be cancelled",
            )

        if order.status in {"confirmed", "processing"}:
            order_items = db.scalars(
                select(OrderItem)
                .where(OrderItem.order_id == order.id)
                .order_by(OrderItem.variant_id, OrderItem.id)
            ).all()
            if not order_items:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Order has no restorable items",
                )

            required_quantities: dict[UUID, int] = {}
            for item in order_items:
                if item.variant_id is None:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="An order item variant is no longer available",
                    )
                required_quantities[item.variant_id] = (
                    required_quantities.get(item.variant_id, 0) + item.quantity
                )

            variant_ids = sorted(required_quantities)
            variants = db.scalars(
                _variant_confirmation_lock_statement(
                    membership.business_id,
                    variant_ids,
                )
            ).all()
            if len(variants) != len(variant_ids):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="An order item variant is no longer available",
                )

            inventory_rows = db.scalars(
                _inventory_confirmation_lock_statement(variant_ids)
            ).all()
            inventories_by_variant = {
                inventory.variant_id: inventory for inventory in inventory_rows
            }

            restorations: list[tuple[UUID, Inventory | None, int, int]] = []
            for variant_id in variant_ids:
                inventory = inventories_by_variant.get(variant_id)
                quantity_before = inventory.quantity if inventory is not None else 0
                quantity_after = (
                    quantity_before + required_quantities[variant_id]
                )
                if quantity_after > MAX_INVENTORY_QUANTITY:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Inventory restoration exceeds the supported quantity",
                    )
                restorations.append(
                    (variant_id, inventory, quantity_before, quantity_after)
                )

            for variant_id, inventory, _, quantity_after in restorations:
                if inventory is None:
                    inventory = Inventory(
                        variant_id=variant_id,
                        quantity=quantity_after,
                    )
                    db.add(inventory)
                    inventories_by_variant[variant_id] = inventory
                else:
                    inventory.quantity = quantity_after

            db.flush()
            for variant_id, _, quantity_before, quantity_after in restorations:
                inventory = inventories_by_variant[variant_id]
                db.add(
                    InventoryAdjustment(
                        inventory_id=inventory.id,
                        order_id=order.id,
                        quantity_before=quantity_before,
                        quantity_after=quantity_after,
                        quantity_delta=quantity_after - quantity_before,
                        reason="Order cancellation",
                        adjusted_by=membership.user_id,
                    )
                )

        order.status = "cancelled"
        order.cancelled_at = func.now()
        db.flush()
        db.refresh(order)
        response = OrderResponse.model_validate(order)
        db.commit()
        return response
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to cancel order") from error
