from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.models import (
    Base,
    Business,
    BusinessMember,
    Customer,
    Inventory,
    InventoryAdjustment,
    Order,
    OrderItem,
    Product,
    ProductVariant,
)
from app.schemas.inventory import MAX_INVENTORY_QUANTITY
from app.routers.orders import (
    _inventory_confirmation_lock_statement,
    _order_customer_lock_statement,
    _order_product_lock_statement,
    _order_confirmation_lock_statement,
    _variant_confirmation_lock_statement,
    router,
)
from app.security import CurrentUser, get_current_user


@pytest.fixture
def database():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        execution_options={"schema_translate_map": {"public": None}},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


def create_client(db: Session, user_id: UUID | None = None) -> TestClient:
    test_app = FastAPI()
    test_app.include_router(router)
    test_app.dependency_overrides[get_db] = lambda: db

    if user_id is not None:
        test_app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id=user_id
        )

    return TestClient(test_app)


def add_business(
    db: Session, user_id: UUID, *, role: str = "owner"
) -> Business:
    business = Business(
        id=uuid4(),
        name="Test business",
        business_type="retail",
    )
    db.add(business)
    db.flush()
    db.add(
        BusinessMember(
            id=uuid4(),
            business_id=business.id,
            user_id=user_id,
            role=role,
        )
    )
    db.commit()
    return business


def add_variant(
    db: Session,
    business_id: UUID,
    *,
    product_name: str = "Product",
    variant_name: str = "Standard",
    price: Decimal = Decimal("10.00"),
    is_active: bool = True,
) -> tuple[Product, ProductVariant]:
    product = Product(
        id=uuid4(),
        business_id=business_id,
        name=product_name,
        is_active=is_active,
    )
    db.add(product)
    db.flush()
    variant = ProductVariant(
        id=uuid4(),
        product_id=product.id,
        name=variant_name,
        price=price,
    )
    db.add(variant)
    db.commit()
    return product, variant


def add_customer(
    db: Session,
    business_id: UUID,
    *,
    name: str = "Registered customer",
    phone: str | None = "555-0100",
) -> Customer:
    customer = Customer(
        id=uuid4(),
        business_id=business_id,
        name=name,
        phone=phone,
    )
    db.add(customer)
    db.commit()
    return customer


def add_order(
    db: Session,
    business_id: UUID,
    items: list[tuple[ProductVariant, int]],
    *,
    order_status: str = "pending",
) -> Order:
    order_id = uuid4()
    subtotal = sum(
        (variant.price * quantity for variant, quantity in items),
        Decimal("0.00"),
    )
    order = Order(
        id=order_id,
        business_id=business_id,
        order_number=f"TEST-{uuid4().hex}",
        status=order_status,
        customer_name="Snapshot customer",
        subtotal=subtotal,
        total=subtotal,
        currency="INR",
        payment_method="cash",
        payment_status="unpaid",
    )
    db.add(order)
    db.flush()
    db.add_all(
        [
            OrderItem(
                order_id=order_id,
                variant_id=variant.id,
                product_name="Snapshot product",
                variant_name=variant.name,
                quantity=quantity,
                unit_price=variant.price,
                line_total=variant.price * quantity,
            )
            for variant, quantity in items
        ]
    )
    db.commit()
    return order


def add_inventory(
    db: Session,
    variant_id: UUID,
    quantity: int,
) -> Inventory:
    inventory = Inventory(
        id=uuid4(),
        variant_id=variant_id,
        quantity=quantity,
    )
    db.add(inventory)
    db.commit()
    return inventory


def order_payload(variant_id: UUID, quantity: int = 1) -> dict:
    return {
        "customer_name": "Guest",
        "items": [{"variant_id": str(variant_id), "quantity": quantity}],
        "payment_method": "cash",
    }


def test_guest_order_creation_uses_database_price_and_pending_status(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id, price=Decimal("11.25"))
    payload = order_payload(variant.id, quantity=2)
    payload["customer_phone"] = "555-0110"

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 201
    data = response.json()
    assert data["business_id"] == str(business.id)
    assert data["customer_id"] is None
    assert data["customer_name"] == "Guest"
    assert data["customer_phone"] == "555-0110"
    assert data["order_number"].startswith("ORD-")
    assert data["status"] == "pending"
    assert data["payment_status"] == "unpaid"
    assert data["currency"] == "INR"
    assert data["subtotal"] == "22.50"
    assert data["total"] == "22.50"
    assert len(data["items"]) == 1
    assert data["items"][0]["unit_price"] == "11.25"
    assert data["items"][0]["line_total"] == "22.50"
    assert data["items"][0]["product_name"] == "Product"
    assert data["items"][0]["variant_name"] == "Standard"


def test_registered_customer_order_snapshots_customer_details(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    customer = add_customer(
        database,
        business.id,
        name="Registered name",
        phone="555-0123",
    )
    _, variant = add_variant(database, business.id)
    payload = order_payload(variant.id)
    payload.pop("customer_name")
    payload["customer_id"] = str(customer.id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 201
    data = response.json()
    assert data["customer_id"] == str(customer.id)
    assert data["customer_name"] == "Registered name"
    assert data["customer_phone"] == "555-0123"


def test_customer_from_another_business_is_rejected(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    other_business = add_business(database, uuid4())
    customer = add_customer(database, other_business.id)
    _, variant = add_variant(database, business.id)
    payload = order_payload(variant.id)
    payload.pop("customer_name")
    payload["customer_id"] = str(customer.id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 404
    assert database.scalars(select(Order.id)).all() == []


def test_missing_customer_is_not_found_without_creating_order(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    payload = order_payload(variant.id)
    payload.pop("customer_name")
    payload["customer_id"] = str(uuid4())

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 404
    assert response.json()["detail"] == "Customer not found"
    assert database.scalars(select(Order.id)).all() == []


def test_variant_from_another_business_is_rejected(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    other_business = add_business(database, uuid4())
    _, foreign_variant = add_variant(database, other_business.id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=order_payload(foreign_variant.id),
        )

    assert response.status_code == 404
    assert database.scalars(select(Order.id)).all() == []


def test_unknown_variant_id_is_rejected(database):
    user_id = uuid4()
    business = add_business(database, user_id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=order_payload(uuid4()),
        )

    assert response.status_code == 404
    assert database.scalars(select(Order.id)).all() == []


def test_variant_of_inactive_product_is_unavailable(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id, is_active=False)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=order_payload(variant.id),
        )

    assert response.status_code == 404
    assert database.scalars(select(Order.id)).all() == []


def test_order_with_active_and_inactive_product_creates_no_partial_order(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, active_variant = add_variant(database, business.id, product_name="Active")
    _, inactive_variant = add_variant(
        database,
        business.id,
        product_name="Inactive",
        is_active=False,
    )
    payload = order_payload(active_variant.id)
    payload["items"].append({"variant_id": str(inactive_variant.id), "quantity": 1})

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 404
    assert database.scalars(select(Order.id)).all() == []


def test_variant_of_active_product_can_be_used_in_new_order(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id, is_active=True)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=order_payload(variant.id),
        )

    assert response.status_code == 201
    assert response.json()["items"][0]["variant_id"] == str(variant.id)
    assert len(database.scalars(select(Order.id)).all()) == 1


def test_multiple_items_use_decimal_line_totals_and_subtotal(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, first_variant = add_variant(
        database,
        business.id,
        product_name="First",
        variant_name="First variant",
        price=Decimal("12.35"),
    )
    _, second_variant = add_variant(
        database,
        business.id,
        product_name="Second",
        variant_name="Second variant",
        price=Decimal("4.10"),
    )
    payload = order_payload(first_variant.id, quantity=3)
    payload["items"].append(
        {"variant_id": str(second_variant.id), "quantity": 2}
    )

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 201
    data = response.json()
    assert Decimal(data["items"][0]["line_total"]) == Decimal("37.05")
    assert Decimal(data["items"][1]["line_total"]) == Decimal("8.20")
    assert Decimal(data["subtotal"]) == Decimal("45.25")
    assert Decimal(data["total"]) == Decimal("45.25")


def test_duplicate_variant_ids_are_rejected_by_order_api(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    payload = order_payload(variant.id)
    payload["items"].append(
        {"variant_id": str(variant.id), "quantity": 2}
    )

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 422
    assert database.scalars(select(Order.id)).all() == []


@pytest.mark.parametrize(
    ("prices", "quantities"),
    [
        ([Decimal("6000000000.00")], [2]),
        ([Decimal("6000000000.00"), Decimal("6000000000.00")], [1, 1]),
    ],
)
def test_monetary_overflow_is_rejected_before_order_creation(
    database,
    prices,
    quantities,
):
    user_id = uuid4()
    business = add_business(database, user_id)
    variants = [
        add_variant(database, business.id, price=price)[1]
        for price in prices
    ]
    payload = order_payload(variants[0].id, quantity=quantities[0])
    payload["items"].extend(
        [
            {"variant_id": str(variant.id), "quantity": quantity}
            for variant, quantity in zip(variants[1:], quantities[1:])
        ]
    )

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 422
    assert database.scalars(select(Order.id)).all() == []
    assert database.scalars(select(OrderItem.id)).all() == []


@pytest.mark.parametrize(
    ("location", "field", "value"),
    [
        ("order", "business_id", str(uuid4())),
        ("order", "order_number", "CLIENT-ORDER"),
        ("order", "status", "completed"),
        ("order", "subtotal", "0.01"),
        ("order", "total", "0.01"),
        ("order", "currency", "USD"),
        ("order", "payment_status", "paid"),
        ("item", "price", "0.01"),
        ("item", "unit_price", "0.01"),
        ("item", "line_total", "0.01"),
    ],
)
def test_client_cannot_supply_backend_controlled_fields(
    database,
    location,
    field,
    value,
):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    payload = order_payload(variant.id)
    if location == "item":
        payload["items"][0][field] = value
    else:
        payload[field] = value

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 422
    assert database.scalars(select(Order.id)).all() == []


def test_order_item_snapshots_do_not_change_with_catalog_updates(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    product, variant = add_variant(
        database,
        business.id,
        product_name="Original product",
        variant_name="Original variant",
        price=Decimal("7.50"),
    )

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=order_payload(variant.id, quantity=2),
        )

    assert response.status_code == 201
    order_id = UUID(response.json()["id"])
    item_id = UUID(response.json()["items"][0]["id"])

    product.name = "Renamed product"
    variant.name = "Renamed variant"
    variant.price = Decimal("99.99")
    database.commit()
    database.expire_all()

    order = database.get(Order, order_id)
    item = database.get(OrderItem, item_id)
    assert order is not None
    assert item is not None
    assert item.product_name == "Original product"
    assert item.variant_name == "Original variant"
    assert item.unit_price == Decimal("7.50")
    assert item.line_total == Decimal("15.00")
    assert order.subtotal == Decimal("15.00")


def test_customer_snapshots_do_not_change_with_profile_updates(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    customer = add_customer(
        database,
        business.id,
        name="Original customer",
        phone="555-0100",
    )
    _, variant = add_variant(database, business.id)
    payload = order_payload(variant.id)
    payload.pop("customer_name")
    payload["customer_id"] = str(customer.id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=payload,
        )

    assert response.status_code == 201
    order_id = UUID(response.json()["id"])
    customer.name = "Changed customer"
    customer.phone = "555-0199"
    database.commit()
    database.expire_all()

    order = database.get(Order, order_id)
    assert order is not None
    assert order.customer_name == "Original customer"
    assert order.customer_phone == "555-0100"


def test_order_creation_does_not_change_inventory_or_create_adjustments(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    inventory = Inventory(
        id=uuid4(),
        variant_id=variant.id,
        quantity=5,
        low_stock_threshold=2,
    )
    database.add(inventory)
    database.commit()

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=order_payload(variant.id, quantity=4),
        )

    assert response.status_code == 201
    database.refresh(inventory)
    assert inventory.quantity == 5
    assert database.scalars(select(InventoryAdjustment.id)).all() == []


def test_failed_order_creation_rolls_back_order_and_items(database, monkeypatch):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)

    def fail_commit():
        raise SQLAlchemyError("sensitive database detail")

    monkeypatch.setattr(database, "commit", fail_commit)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=order_payload(variant.id, quantity=2),
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "Unable to create order"
    assert "sensitive database detail" not in response.text
    assert database.scalars(select(Order.id)).all() == []
    assert database.scalars(select(OrderItem.id)).all() == []


@pytest.mark.parametrize(
    ("user_id", "expected_status"),
    [
        (None, 401),
        (uuid4(), 403),
    ],
)
def test_unauthorized_business_order_creation_is_rejected(
    database,
    user_id,
    expected_status,
):
    business = add_business(database, uuid4())
    _, variant = add_variant(database, business.id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/orders",
            json=order_payload(variant.id),
        )

    assert response.status_code == expected_status
    assert database.scalars(select(Order.id)).all() == []


def test_orders_router_is_registered_on_main_app():
    from app.main import app

    paths = app.openapi()["paths"]
    assert sorted(paths["/businesses/{business_id}/orders"]) == ["post"]
    assert "patch" in paths[
        "/businesses/{business_id}/orders/{order_id}/confirm"
    ]
    assert "patch" in paths[
        "/businesses/{business_id}/orders/{order_id}/cancel"
    ]


def test_order_confirmation_deducts_all_items_and_records_adjustments(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, first_variant = add_variant(database, business.id)
    _, second_variant = add_variant(
        database,
        business.id,
        variant_name="Large",
        price=Decimal("3.25"),
    )
    order = add_order(
        database,
        business.id,
        [(first_variant, 2), (second_variant, 3)],
    )
    first_inventory = add_inventory(database, first_variant.id, 5)
    second_inventory = add_inventory(database, second_variant.id, 7)
    original_subtotal = order.subtotal
    original_total = order.total
    original_payment_details = (
        order.currency,
        order.payment_method,
        order.payment_status,
    )
    original_item_values = [
        (item.product_name, item.variant_name, item.unit_price, item.line_total)
        for item in order.items
    ]

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/confirm"
        )

    assert response.status_code == 200
    response_data = response.json()
    assert response_data["status"] == "confirmed"
    assert response_data["confirmed_at"] is not None
    assert Decimal(response_data["subtotal"]) == original_subtotal
    assert Decimal(response_data["total"]) == original_total
    assert (
        response_data["currency"],
        response_data["payment_method"],
        response_data["payment_status"],
    ) == original_payment_details
    assert database.get(Inventory, first_inventory.id).quantity == 3
    assert database.get(Inventory, second_inventory.id).quantity == 4

    adjustments = database.scalars(
        select(InventoryAdjustment).where(
            InventoryAdjustment.order_id == order.id
        )
    ).all()
    assert len(adjustments) == 2
    adjustments_by_inventory = {
        adjustment.inventory_id: adjustment for adjustment in adjustments
    }
    assert (
        adjustments_by_inventory[first_inventory.id].quantity_before,
        adjustments_by_inventory[first_inventory.id].quantity_after,
        adjustments_by_inventory[first_inventory.id].quantity_delta,
    ) == (5, 3, -2)
    assert (
        adjustments_by_inventory[second_inventory.id].quantity_before,
        adjustments_by_inventory[second_inventory.id].quantity_after,
        adjustments_by_inventory[second_inventory.id].quantity_delta,
    ) == (7, 4, -3)
    assert all(
        adjustment.reason == "Order confirmation"
        and adjustment.adjusted_by == user_id
        for adjustment in adjustments
    )
    assert all(adjustment.order_id == order.id for adjustment in adjustments)

    database.refresh(order)
    assert order.status == "confirmed"
    assert order.confirmed_at is not None
    assert order.subtotal == original_subtotal
    assert order.total == original_total
    assert (
        order.currency,
        order.payment_method,
        order.payment_status,
    ) == original_payment_details
    assert [
        (item.product_name, item.variant_name, item.unit_price, item.line_total)
        for item in order.items
    ] == original_item_values


def test_insufficient_stock_rolls_back_every_order_item(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, first_variant = add_variant(database, business.id)
    _, second_variant = add_variant(database, business.id, variant_name="Large")
    order = add_order(
        database,
        business.id,
        [(first_variant, 2), (second_variant, 2)],
    )
    inventories = {
        first_variant.id: add_inventory(database, first_variant.id, 5),
        second_variant.id: add_inventory(database, second_variant.id, 1),
    }

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/confirm"
        )

    assert response.status_code == 409
    assert {
        variant_id: database.get(Inventory, inventory.id).quantity
        for variant_id, inventory in inventories.items()
    } == {first_variant.id: 5, second_variant.id: 1}
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "pending"
    assert order.confirmed_at is None


def test_missing_inventory_is_zero_stock_and_not_created(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(database, business.id, [(variant, 1)])

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/confirm"
        )

    assert response.status_code == 409
    assert database.scalar(
        select(Inventory.id).where(Inventory.variant_id == variant.id)
    ) is None
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "pending"


def test_order_from_another_business_is_not_found(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    other_business = add_business(database, uuid4())
    _, other_variant = add_variant(database, other_business.id)
    other_order = add_order(
        database,
        other_business.id,
        [(other_variant, 1)],
    )
    inventory = add_inventory(database, other_variant.id, 4)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{other_order.id}/confirm"
        )

    assert response.status_code == 404
    assert database.get(Inventory, inventory.id).quantity == 4
    database.refresh(other_order)
    assert other_order.status == "pending"


def test_order_with_foreign_business_variant_is_rejected(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    other_business = add_business(database, uuid4())
    _, foreign_variant = add_variant(database, other_business.id)
    order = add_order(database, business.id, [(foreign_variant, 1)])
    inventory = add_inventory(database, foreign_variant.id, 4)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/confirm"
        )

    assert response.status_code == 409
    assert database.get(Inventory, inventory.id).quantity == 4
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "pending"


def test_non_pending_order_cannot_be_confirmed(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(
        database,
        business.id,
        [(variant, 1)],
        order_status="processing",
    )
    inventory = add_inventory(database, variant.id, 4)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/confirm"
        )

    assert response.status_code == 409
    assert database.get(Inventory, inventory.id).quantity == 4
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "processing"
    assert order.confirmed_at is None


def test_repeated_confirmation_does_not_deduct_stock_twice(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(database, business.id, [(variant, 2)])
    inventory = add_inventory(database, variant.id, 5)

    with create_client(database, user_id) as client:
        first_response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/confirm"
        )
        second_response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/confirm"
        )

    assert first_response.status_code == 200
    assert second_response.status_code == 409
    assert database.get(Inventory, inventory.id).quantity == 3
    assert len(
        database.scalars(
            select(InventoryAdjustment).where(
                InventoryAdjustment.order_id == order.id
            )
        ).all()
    ) == 1


@pytest.mark.parametrize(
    ("authenticated", "expected_status"),
    [(False, 401), (True, 403)],
)
def test_order_confirmation_requires_business_membership(
    database,
    authenticated,
    expected_status,
):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(database, business.id, [(variant, 1)])
    inventory = add_inventory(database, variant.id, 4)
    requester_id = uuid4() if authenticated else None

    with create_client(database, requester_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/confirm"
        )

    assert response.status_code == expected_status
    assert database.get(Inventory, inventory.id).quantity == 4
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "pending"


def test_confirmation_queries_request_postgresql_locks_in_uuid_order():
    business_id = uuid4()
    order_id = uuid4()
    variant_ids = sorted([uuid4(), uuid4()])

    order_sql = str(
        _order_confirmation_lock_statement(
            business_id,
            order_id,
        ).compile(dialect=postgresql.dialect())
    )
    variant_sql = str(
        _variant_confirmation_lock_statement(
            business_id,
            variant_ids,
        ).compile(dialect=postgresql.dialect())
    )
    inventory_sql = str(
        _inventory_confirmation_lock_statement(
            variant_ids,
        ).compile(dialect=postgresql.dialect())
    )

    assert "FOR UPDATE OF orders" in order_sql
    assert "ORDER BY public.product_variants.id" in variant_sql
    assert "FOR UPDATE OF product_variants" in variant_sql
    assert "ORDER BY public.inventory.variant_id" in inventory_sql
    assert "FOR UPDATE OF inventory" in inventory_sql


def test_order_product_locks_are_scoped_and_deterministic():
    business_id = uuid4()
    first_variant_id = uuid4()
    second_variant_id = uuid4()

    forward_sql = str(
        _order_product_lock_statement(
            business_id,
            [first_variant_id, second_variant_id],
        ).compile(dialect=postgresql.dialect())
    )
    reverse_sql = str(
        _order_product_lock_statement(
            business_id,
            [second_variant_id, first_variant_id],
        ).compile(dialect=postgresql.dialect())
    )

    assert forward_sql == reverse_sql
    assert "public.products.business_id" in forward_sql
    assert "public.product_variants.id IN" in forward_sql
    assert "ORDER BY public.products.id" in forward_sql
    assert "FOR UPDATE OF products" in forward_sql
    assert "FOR UPDATE OF product_variants" not in forward_sql


def test_order_customer_lock_is_business_scoped_and_targets_customer_row():
    business_id = uuid4()
    customer_id = uuid4()

    statement = _order_customer_lock_statement(business_id, customer_id)
    sql = str(statement.compile(dialect=postgresql.dialect()))

    assert "public.customers.business_id" in sql
    assert "public.customers.id" in sql
    assert "FOR UPDATE OF customers" in sql


def test_pending_order_cancellation_does_not_change_inventory(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(database, business.id, [(variant, 2)])
    inventory = add_inventory(database, variant.id, 5)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert response.json()["cancelled_at"] is not None
    assert database.get(Inventory, inventory.id).quantity == 5
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "cancelled"
    assert order.cancelled_at is not None


@pytest.mark.parametrize("order_status", ["confirmed", "processing"])
def test_confirmed_and_processing_orders_restore_inventory(
    database,
    order_status,
):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(
        database,
        business.id,
        [(variant, 2)],
        order_status=order_status,
    )
    inventory = add_inventory(database, variant.id, 3)
    original_order_values = (
        order.subtotal,
        order.total,
        order.currency,
        order.payment_method,
        order.payment_status,
    )
    original_item_values = [
        (item.product_name, item.variant_name, item.unit_price, item.line_total)
        for item in order.items
    ]

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert response.status_code == 200
    response_data = response.json()
    assert response_data["status"] == "cancelled"
    assert response_data["cancelled_at"] is not None
    assert database.get(Inventory, inventory.id).quantity == 5
    adjustment = database.scalar(
        select(InventoryAdjustment).where(
            InventoryAdjustment.order_id == order.id
        )
    )
    assert adjustment is not None
    assert adjustment.inventory_id == inventory.id
    assert adjustment.quantity_before == 3
    assert adjustment.quantity_after == 5
    assert adjustment.quantity_delta == 2
    assert adjustment.reason == "Order cancellation"
    assert adjustment.adjusted_by == user_id

    database.refresh(order)
    assert order.status == "cancelled"
    assert order.cancelled_at is not None
    assert (
        order.subtotal,
        order.total,
        order.currency,
        order.payment_method,
        order.payment_status,
    ) == original_order_values
    assert [
        (item.product_name, item.variant_name, item.unit_price, item.line_total)
        for item in order.items
    ] == original_item_values


@pytest.mark.parametrize("order_status", ["completed", "rejected"])
def test_completed_and_rejected_orders_cannot_be_cancelled(
    database,
    order_status,
):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(
        database,
        business.id,
        [(variant, 1)],
        order_status=order_status,
    )
    inventory = add_inventory(database, variant.id, 4)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert response.status_code == 409
    assert database.get(Inventory, inventory.id).quantity == 4
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == order_status
    assert order.cancelled_at is None


def test_repeated_cancellation_does_not_restore_inventory_twice(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(
        database,
        business.id,
        [(variant, 2)],
        order_status="confirmed",
    )
    inventory = add_inventory(database, variant.id, 3)

    with create_client(database, user_id) as client:
        first_response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )
        second_response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert first_response.status_code == 200
    assert second_response.status_code == 409
    assert database.get(Inventory, inventory.id).quantity == 5
    assert len(
        database.scalars(
            select(InventoryAdjustment).where(
                InventoryAdjustment.order_id == order.id
            )
        ).all()
    ) == 1


def test_foreign_business_order_cannot_be_cancelled(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    other_business = add_business(database, uuid4())
    _, variant = add_variant(database, other_business.id)
    order = add_order(
        database,
        other_business.id,
        [(variant, 2)],
        order_status="confirmed",
    )
    inventory = add_inventory(database, variant.id, 3)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert response.status_code == 404
    assert database.get(Inventory, inventory.id).quantity == 3
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "confirmed"
    assert order.cancelled_at is None


def test_foreign_business_variant_prevents_inventory_restoration(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    other_business = add_business(database, uuid4())
    _, foreign_variant = add_variant(database, other_business.id)
    order = add_order(
        database,
        business.id,
        [(foreign_variant, 2)],
        order_status="confirmed",
    )
    inventory = add_inventory(database, foreign_variant.id, 3)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert response.status_code == 409
    assert database.get(Inventory, inventory.id).quantity == 3
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "confirmed"
    assert order.cancelled_at is None


def test_cancellation_aggregates_duplicate_items_and_restores_multiple_variants(
    database,
):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, first_variant = add_variant(database, business.id)
    _, second_variant = add_variant(database, business.id, variant_name="Large")
    order = add_order(
        database,
        business.id,
        [(first_variant, 2), (first_variant, 3), (second_variant, 1)],
        order_status="processing",
    )
    first_inventory = add_inventory(database, first_variant.id, 4)
    second_inventory = add_inventory(database, second_variant.id, 0)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert response.status_code == 200
    assert database.get(Inventory, first_inventory.id).quantity == 9
    assert database.get(Inventory, second_inventory.id).quantity == 1
    adjustments = database.scalars(
        select(InventoryAdjustment).where(
            InventoryAdjustment.order_id == order.id
        )
    ).all()
    assert len(adjustments) == 2
    quantities_by_inventory = {
        adjustment.inventory_id: (
            adjustment.quantity_before,
            adjustment.quantity_after,
            adjustment.quantity_delta,
        )
        for adjustment in adjustments
    }
    assert quantities_by_inventory == {
        first_inventory.id: (4, 9, 5),
        second_inventory.id: (0, 1, 1),
    }


def test_cancellation_recreates_missing_inventory_for_restoration(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(
        database,
        business.id,
        [(variant, 3)],
        order_status="confirmed",
    )

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert response.status_code == 200
    inventory = database.scalar(
        select(Inventory).where(Inventory.variant_id == variant.id)
    )
    assert inventory is not None
    assert inventory.quantity == 3
    adjustment = database.scalar(
        select(InventoryAdjustment).where(
            InventoryAdjustment.order_id == order.id
        )
    )
    assert adjustment is not None
    assert (adjustment.quantity_before, adjustment.quantity_after) == (0, 3)
    assert adjustment.quantity_delta == 3


def test_inventory_overflow_rolls_back_order_cancellation(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(
        database,
        business.id,
        [(variant, 2)],
        order_status="confirmed",
    )
    inventory = add_inventory(
        database,
        variant.id,
        MAX_INVENTORY_QUANTITY - 1,
    )

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert response.status_code == 409
    assert database.get(Inventory, inventory.id).quantity == (
        MAX_INVENTORY_QUANTITY - 1
    )
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "confirmed"
    assert order.cancelled_at is None


def test_failed_inventory_restoration_rolls_back_cancellation(
    database,
    monkeypatch,
):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(
        database,
        business.id,
        [(variant, 2)],
        order_status="confirmed",
    )
    inventory = add_inventory(database, variant.id, 3)
    original_flush = database.flush

    def fail_flush(*args, **kwargs):
        if any(isinstance(entity, Inventory) for entity in database.dirty):
            raise SQLAlchemyError("simulated inventory restoration failure")
        return original_flush(*args, **kwargs)

    monkeypatch.setattr(database, "flush", fail_flush)
    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )
    monkeypatch.setattr(database, "flush", original_flush)

    assert response.status_code == 500
    assert "simulated inventory restoration failure" not in response.text
    assert database.get(Inventory, inventory.id).quantity == 3
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "confirmed"
    assert order.cancelled_at is None


@pytest.mark.parametrize(
    ("authenticated", "expected_status"),
    [(False, 401), (True, 403)],
)
def test_order_cancellation_requires_business_membership(
    database,
    authenticated,
    expected_status,
):
    user_id = uuid4()
    business = add_business(database, user_id)
    _, variant = add_variant(database, business.id)
    order = add_order(
        database,
        business.id,
        [(variant, 1)],
        order_status="confirmed",
    )
    inventory = add_inventory(database, variant.id, 4)
    requester_id = uuid4() if authenticated else None

    with create_client(database, requester_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/orders/{order.id}/cancel"
        )

    assert response.status_code == expected_status
    assert database.get(Inventory, inventory.id).quantity == 4
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.order_id == order.id
        )
    ) is None
    database.refresh(order)
    assert order.status == "confirmed"
    assert order.cancelled_at is None


@pytest.mark.parametrize(
    ("role", "write_status"),
    [("owner", 200), ("admin", 200), ("member", 403)],
)
def test_order_mutations_require_owner_or_admin(database, role, write_status):
    user_id = uuid4()
    business = add_business(database, user_id, role=role)
    _, variant = add_variant(database, business.id)
    inventory = add_inventory(database, variant.id, 5)
    pending_order = add_order(database, business.id, [(variant, 1)])

    with create_client(database, user_id) as client:
        create_response = client.post(
            f"/businesses/{business.id}/orders",
            json=order_payload(variant.id),
        )
        confirm_response = client.patch(
            f"/businesses/{business.id}/orders/{pending_order.id}/confirm"
        )
        cancel_response = client.patch(
            f"/businesses/{business.id}/orders/{pending_order.id}/cancel"
        )

    expected_create_status = 201 if role in {"owner", "admin"} else 403
    assert create_response.status_code == expected_create_status
    assert confirm_response.status_code == write_status
    assert cancel_response.status_code == write_status
    database.refresh(pending_order)
    database.refresh(inventory)
    assert pending_order.status == (
        "cancelled" if role in {"owner", "admin"} else "pending"
    )
    assert inventory.quantity == 5
    adjustments = database.scalars(
        select(InventoryAdjustment).where(
            InventoryAdjustment.order_id == pending_order.id
        )
    ).all()
    assert len(adjustments) == (2 if role in {"owner", "admin"} else 0)
