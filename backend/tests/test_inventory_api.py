from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.models import (
    Base,
    Business,
    BusinessMember,
    Inventory,
    InventoryAdjustment,
    Product,
    ProductVariant,
)
from app.schemas.inventory import (
    MAX_INVENTORY_QUANTITY,
    MIN_INVENTORY_DELTA,
    InventoryUpdate,
    StockAdjustmentCreate,
)
from app.routers.inventory import (
    _get_business_variant,
    _get_variant_inventory,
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
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
    engine.dispose()


def create_client(db: Session, user_id=None) -> TestClient:
    test_app = FastAPI()
    test_app.include_router(router)
    test_app.dependency_overrides[get_db] = lambda: db

    if user_id is not None:
        test_app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id=user_id
        )

    return TestClient(test_app)


def add_business_inventory(
    db: Session,
    user_id,
    *,
    business_name: str,
    variant_name: str = "Standard",
    quantity: int | None = None,
    threshold: int = 5,
    role: str = "owner",
):
    business = Business(
        id=uuid4(),
        name=business_name,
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

    product = Product(
        id=uuid4(),
        business_id=business.id,
        name=f"{business_name} product",
    )
    db.add(product)
    db.flush()
    variant = ProductVariant(
        id=uuid4(),
        product_id=product.id,
        name=variant_name,
        price="10.00",
    )
    db.add(variant)
    db.flush()

    inventory = None
    if quantity is not None:
        inventory = Inventory(
            id=uuid4(),
            variant_id=variant.id,
            quantity=quantity,
            low_stock_threshold=threshold,
        )
        db.add(inventory)
    db.commit()
    return business, product, variant, inventory


def add_inventory_to_business(
    db: Session,
    business_id,
    *,
    variant_name: str,
    quantity: int,
):
    product = Product(
        id=uuid4(),
        business_id=business_id,
        name=f"{variant_name} product",
    )
    db.add(product)
    db.flush()
    variant = ProductVariant(
        id=uuid4(),
        product_id=product.id,
        name=variant_name,
        price="10.00",
    )
    db.add(variant)
    db.flush()
    inventory = Inventory(
        id=uuid4(),
        variant_id=variant.id,
        quantity=quantity,
    )
    db.add(inventory)
    db.commit()
    return variant, inventory


def add_inventory_records(db: Session, business_id, count: int) -> list[Inventory]:
    products = [
        Product(
            id=uuid4(),
            business_id=business_id,
            name=f"Inventory product {index}",
        )
        for index in range(count)
    ]
    db.add_all(products)
    db.flush()

    variants = [
        ProductVariant(
            id=uuid4(),
            product_id=product.id,
            name="Standard",
            price="10.00",
        )
        for product in products
    ]
    db.add_all(variants)
    db.flush()

    inventories = [
        Inventory(
            id=uuid4(),
            variant_id=variant.id,
            quantity=index,
        )
        for index, variant in enumerate(variants)
    ]
    db.add_all(inventories)
    db.commit()
    return inventories


def test_unauthenticated_user_cannot_access_inventory(database):
    business_id = uuid4()

    with create_client(database) as client:
        response = client.get(f"/businesses/{business_id}/inventory")

    assert response.status_code == 401


def test_inventory_listing_is_scoped_to_authorized_business(database):
    user_id = uuid4()
    business, _, first_variant, first_inventory = add_business_inventory(
        database,
        user_id,
        business_name="Own business",
        quantity=7,
    )
    second_variant, second_inventory = add_inventory_to_business(
        database,
        business.id,
        variant_name="Premium",
        quantity=2,
    )
    archived_product = database.get(Product, second_variant.product_id)
    archived_product.is_active = False
    database.commit()
    add_business_inventory(
        database,
        uuid4(),
        business_name="Other business",
        quantity=99,
    )

    with create_client(database, user_id) as client:
        response = client.get(f"/businesses/{business.id}/inventory")

    assert response.status_code == 200
    data = response.json()
    assert data["page"] == 1
    assert data["page_size"] == 20
    assert data["total"] == 2
    items = data["items"]
    assert {item["variant_id"] for item in items} == {
        str(first_variant.id),
        str(second_variant.id),
    }
    assert {item["id"] for item in items} == {
        str(first_inventory.id),
        str(second_inventory.id),
    }


def test_inventory_listing_paginates_with_stable_order_and_total(database):
    user_id = uuid4()
    business = add_business_inventory(
        database,
        user_id,
        business_name="Paginated business",
    )[0]
    add_inventory_records(database, business.id, 23)
    expected_inventory = database.scalars(
        select(Inventory)
        .join(ProductVariant, Inventory.variant_id == ProductVariant.id)
        .join(Product, ProductVariant.product_id == Product.id)
        .where(Product.business_id == business.id)
        .order_by(Inventory.updated_at, Inventory.id)
    ).all()

    with create_client(database, user_id) as client:
        default_response = client.get(f"/businesses/{business.id}/inventory")
        first_page = client.get(
            f"/businesses/{business.id}/inventory?page=1&page_size=7"
        )
        second_page = client.get(
            f"/businesses/{business.id}/inventory?page=2&page_size=7"
        )
        last_page = client.get(
            f"/businesses/{business.id}/inventory?page=5&page_size=7"
        )

    default_data = default_response.json()
    assert default_data["page"] == 1
    assert default_data["page_size"] == 20
    assert default_data["total"] == 23
    assert len(default_data["items"]) == 20

    first_data = first_page.json()
    second_data = second_page.json()
    assert first_data["page"] == 1
    assert first_data["page_size"] == 7
    assert first_data["total"] == 23
    assert len(first_data["items"]) == 7
    assert len(second_data["items"]) == 7
    assert [
        item["id"] for item in first_data["items"] + second_data["items"]
    ] == [str(inventory.id) for inventory in expected_inventory[:14]]
    assert last_page.json() == {
        "items": [],
        "page": 5,
        "page_size": 7,
        "total": 23,
    }


def test_inventory_listing_accepts_maximum_page_size(database):
    user_id = uuid4()
    business = add_business_inventory(
        database,
        user_id,
        business_name="Maximum page business",
    )[0]
    add_inventory_records(database, business.id, 101)

    with create_client(database, user_id) as client:
        response = client.get(
            f"/businesses/{business.id}/inventory?page_size=100"
        )

    assert response.status_code == 200
    assert response.json()["page_size"] == 100
    assert response.json()["total"] == 101
    assert len(response.json()["items"]) == 100


@pytest.mark.parametrize("query", ["page=0", "page_size=0", "page_size=101"])
def test_inventory_listing_rejects_invalid_pagination(database, query):
    user_id = uuid4()
    business = add_business_inventory(
        database,
        user_id,
        business_name="Invalid pagination business",
    )[0]

    with create_client(database, user_id) as client:
        response = client.get(f"/businesses/{business.id}/inventory?{query}")

    assert response.status_code == 422


def test_user_cannot_list_another_business_inventory(database):
    own_business, _, _, _ = add_business_inventory(
        database,
        uuid4(),
        business_name="Own business",
        quantity=1,
    )
    other_business, _, _, _ = add_business_inventory(
        database,
        uuid4(),
        business_name="Other business",
        quantity=2,
    )
    user_id = database.scalar(
        select(BusinessMember.user_id).where(
            BusinessMember.business_id == own_business.id
        )
    )

    with create_client(database, user_id) as client:
        response = client.get(f"/businesses/{other_business.id}/inventory")

    assert response.status_code == 403


def test_inventory_can_be_retrieved_for_authorized_variant(database):
    user_id = uuid4()
    business, _, variant, inventory = add_business_inventory(
        database,
        user_id,
        business_name="Test business",
        quantity=4,
        threshold=6,
    )

    with create_client(database, user_id) as client:
        response = client.get(
            f"/businesses/{business.id}/inventory/{variant.id}"
        )

    assert response.status_code == 200
    assert response.json()["id"] == str(inventory.id)
    assert response.json()["quantity"] == 4
    assert response.json()["low_stock_threshold"] == 6
    assert response.json()["is_low_stock"] is True


def test_patch_updates_quantity_threshold_and_history_atomically(database):
    user_id = uuid4()
    business, _, variant, inventory = add_business_inventory(
        database,
        user_id,
        business_name="Test business",
        quantity=4,
        threshold=5,
    )

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/inventory/{variant.id}",
            json={"quantity": 11, "low_stock_threshold": 3},
        )

    assert response.status_code == 200
    assert response.json()["quantity"] == 11
    assert response.json()["low_stock_threshold"] == 3
    assert response.json()["is_low_stock"] is False

    adjustment = database.scalar(
        select(InventoryAdjustment).where(
            InventoryAdjustment.inventory_id == inventory.id
        )
    )
    assert adjustment is not None
    assert adjustment.quantity_before == 4
    assert adjustment.quantity_after == 11
    assert adjustment.quantity_delta == 7
    assert adjustment.adjusted_by == user_id


@pytest.mark.parametrize(
    "payload",
    [
        {"quantity": -1},
        {"low_stock_threshold": -1},
        {"quantity": None},
        {},
    ],
)
def test_patch_rejects_negative_or_empty_inventory_updates(database, payload):
    user_id = uuid4()
    business, _, variant, _ = add_business_inventory(
        database,
        user_id,
        business_name="Test business",
        quantity=3,
    )

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/inventory/{variant.id}",
            json=payload,
        )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("quantity", True),
        ("quantity", False),
        ("quantity", 3.5),
        ("quantity", "3"),
        ("low_stock_threshold", True),
        ("low_stock_threshold", False),
        ("low_stock_threshold", 3.5),
        ("low_stock_threshold", "3"),
    ],
)
def test_patch_rejects_non_integer_inventory_values(database, field, value):
    user_id = uuid4()
    business, _, variant, inventory = add_business_inventory(
        database,
        user_id,
        business_name="Test business",
        quantity=3,
    )

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/inventory/{variant.id}",
            json={field: value},
        )

    assert response.status_code == 422
    database.refresh(inventory)
    assert inventory.quantity == 3
    assert inventory.low_stock_threshold == 5


@pytest.mark.parametrize("value", [True, False, 3.5, "3"])
def test_stock_adjustment_rejects_non_integer_deltas(database, value):
    user_id = uuid4()
    business, _, variant, inventory = add_business_inventory(
        database,
        user_id,
        business_name="Test business",
        quantity=3,
    )

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/inventory/{variant.id}/adjustments",
            json={"quantity_delta": value, "reason": "Test adjustment"},
        )

    assert response.status_code == 422
    database.refresh(inventory)
    assert inventory.quantity == 3
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.inventory_id == inventory.id
        )
    ) is None


def test_inventory_integer_fields_preserve_valid_and_boundary_values():
    update = InventoryUpdate(
        quantity=MAX_INVENTORY_QUANTITY,
        low_stock_threshold=MAX_INVENTORY_QUANTITY,
    )
    assert update.quantity == MAX_INVENTORY_QUANTITY
    assert update.low_stock_threshold == MAX_INVENTORY_QUANTITY
    assert InventoryUpdate(quantity=12, low_stock_threshold=4).quantity == 12

    assert (
        StockAdjustmentCreate(quantity_delta=MAX_INVENTORY_QUANTITY, reason="Max")
        .quantity_delta
        == MAX_INVENTORY_QUANTITY
    )
    assert (
        StockAdjustmentCreate(quantity_delta=MIN_INVENTORY_DELTA, reason="Min")
        .quantity_delta
        == MIN_INVENTORY_DELTA
    )

    with pytest.raises(ValidationError):
        InventoryUpdate(quantity=MAX_INVENTORY_QUANTITY + 1)
    with pytest.raises(ValidationError):
        InventoryUpdate(low_stock_threshold=MAX_INVENTORY_QUANTITY + 1)
    with pytest.raises(ValidationError):
        InventoryUpdate(quantity=-1)
    with pytest.raises(ValidationError):
        StockAdjustmentCreate(
            quantity_delta=MAX_INVENTORY_QUANTITY + 1,
            reason="Too large",
        )
    with pytest.raises(ValidationError):
        StockAdjustmentCreate(
            quantity_delta=MIN_INVENTORY_DELTA - 1,
            reason="Too small",
        )
    with pytest.raises(ValidationError):
        StockAdjustmentCreate(quantity_delta=0, reason="Zero")


def test_inventory_api_accepts_valid_integer_and_maximum_quantities(database):
    user_id = uuid4()
    business, _, variant, inventory = add_business_inventory(
        database,
        user_id,
        business_name="Test business",
        quantity=3,
    )

    with create_client(database, user_id) as client:
        valid_update = client.patch(
            f"/businesses/{business.id}/inventory/{variant.id}",
            json={"quantity": 12, "low_stock_threshold": 4},
        )
        maximum_update = client.patch(
            f"/businesses/{business.id}/inventory/{variant.id}",
            json={
                "quantity": MAX_INVENTORY_QUANTITY,
                "low_stock_threshold": MAX_INVENTORY_QUANTITY,
            },
        )
        over_limit_update = client.patch(
            f"/businesses/{business.id}/inventory/{variant.id}",
            json={"quantity": MAX_INVENTORY_QUANTITY + 1},
        )

    assert valid_update.status_code == 200
    assert valid_update.json()["quantity"] == 12
    assert maximum_update.status_code == 200
    assert maximum_update.json()["quantity"] == MAX_INVENTORY_QUANTITY
    assert maximum_update.json()["low_stock_threshold"] == MAX_INVENTORY_QUANTITY
    assert over_limit_update.status_code == 422
    database.refresh(inventory)
    assert inventory.quantity == MAX_INVENTORY_QUANTITY


def test_inventory_variant_from_another_business_is_not_accessible(database):
    user_id = uuid4()
    own_business, _, _, _ = add_business_inventory(
        database,
        user_id,
        business_name="Own business",
        quantity=1,
    )
    other_business, _, other_variant, _ = add_business_inventory(
        database,
        uuid4(),
        business_name="Other business",
        quantity=2,
    )

    with create_client(database, user_id) as client:
        response = client.get(
            f"/businesses/{own_business.id}/inventory/{other_variant.id}"
        )

    assert response.status_code == 404
    assert own_business.id != other_business.id


def test_stock_adjustment_is_recorded_and_history_is_business_scoped(database):
    user_id = uuid4()
    business, _, variant, _ = add_business_inventory(
        database,
        user_id,
        business_name="Test business",
        quantity=10,
    )

    with create_client(database, user_id) as client:
        adjustment_response = client.post(
            f"/businesses/{business.id}/inventory/{variant.id}/adjustments",
            json={"quantity_delta": -3, "reason": "  Damaged stock  "},
        )
        history_response = client.get(
            f"/businesses/{business.id}/inventory/{variant.id}/adjustments"
        )

    assert adjustment_response.status_code == 201
    result = adjustment_response.json()
    assert result["inventory"]["quantity"] == 7
    assert result["adjustment"]["quantity_before"] == 10
    assert result["adjustment"]["quantity_after"] == 7
    assert result["adjustment"]["quantity_delta"] == -3
    assert result["adjustment"]["reason"] == "Damaged stock"
    assert result["adjustment"]["adjusted_by"] == str(user_id)

    assert history_response.status_code == 200
    assert len(history_response.json()) == 1
    assert history_response.json()[0]["id"] == result["adjustment"]["id"]


def test_member_can_adjust_inventory_for_archived_product(database):
    user_id = uuid4()
    business, product, variant, inventory = add_business_inventory(
        database,
        user_id,
        business_name="Archived product business",
        quantity=3,
        role="member",
    )
    product.is_active = False
    database.commit()

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/inventory/{variant.id}/adjustments",
            json={"quantity_delta": 2, "reason": "Archived stock count"},
        )

    assert response.status_code == 201
    assert response.json()["inventory"]["quantity"] == 5
    assert response.json()["adjustment"]["quantity_before"] == 3
    assert response.json()["adjustment"]["quantity_after"] == 5
    database.refresh(inventory)
    assert inventory.quantity == 5


def test_adjustment_history_is_not_visible_to_another_business(database):
    user_id = uuid4()
    own_business, _, _, _ = add_business_inventory(
        database,
        user_id,
        business_name="Own business",
        quantity=1,
    )
    other_business, _, other_variant, _ = add_business_inventory(
        database,
        uuid4(),
        business_name="Other business",
        quantity=2,
    )

    with create_client(database, user_id) as client:
        response = client.get(
            f"/businesses/{other_business.id}/inventory/"
            f"{other_variant.id}/adjustments"
        )

    assert response.status_code == 403
    assert own_business.id != other_business.id


def test_failed_adjustment_rolls_back_inventory_and_history(database, monkeypatch):
    user_id = uuid4()
    business, _, variant, inventory = add_business_inventory(
        database,
        user_id,
        business_name="Test business",
        quantity=8,
    )

    def fail_commit():
        raise SQLAlchemyError("simulated database failure")

    monkeypatch.setattr(database, "commit", fail_commit)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/inventory/{variant.id}/adjustments",
            json={"quantity_delta": 2, "reason": "Restock"},
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "Unable to adjust inventory"
    database.refresh(inventory)
    assert inventory.quantity == 8
    assert database.scalar(
        select(InventoryAdjustment.id).where(
            InventoryAdjustment.inventory_id == inventory.id
        )
    ) is None


def test_sequential_adjustments_preserve_each_quantity_change(database):
    user_id = uuid4()
    business, _, variant, _ = add_business_inventory(
        database,
        user_id,
        business_name="Test business",
        quantity=10,
    )

    with create_client(database, user_id) as client:
        first_response = client.post(
            f"/businesses/{business.id}/inventory/{variant.id}/adjustments",
            json={"quantity_delta": 3, "reason": "First restock"},
        )
        second_response = client.post(
            f"/businesses/{business.id}/inventory/{variant.id}/adjustments",
            json={"quantity_delta": 2, "reason": "Second restock"},
        )

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    assert first_response.json()["inventory"]["quantity"] == 13
    assert second_response.json()["inventory"]["quantity"] == 15
    assert second_response.json()["adjustment"]["quantity_before"] == 13
    assert second_response.json()["adjustment"]["quantity_after"] == 15


def test_stock_writes_request_postgresql_row_locks():
    class CapturingSession:
        statement = None

        def scalar(self, statement):
            self.statement = statement
            return None

    db = CapturingSession()
    _get_business_variant(db, uuid4(), uuid4(), lock=True)
    variant_sql = str(db.statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE OF product_variants" in variant_sql

    _get_variant_inventory(db, uuid4(), lock=True)
    inventory_sql = str(db.statement.compile(dialect=postgresql.dialect()))
    assert "FOR UPDATE" in inventory_sql


@pytest.mark.parametrize("role", ["owner", "admin", "member"])
def test_inventory_read_and_write_permissions_are_available_to_every_role(
    database, role
):
    user_id = uuid4()
    business, _, variant, inventory = add_business_inventory(
        database,
        user_id,
        business_name=f"{role} business",
        quantity=3,
        role=role,
    )

    with create_client(database, user_id) as client:
        list_response = client.get(f"/businesses/{business.id}/inventory")
        update_response = client.patch(
            f"/businesses/{business.id}/inventory/{variant.id}",
            json={"quantity": 6},
        )
        adjustment_response = client.post(
            f"/businesses/{business.id}/inventory/{variant.id}/adjustments",
            json={"quantity_delta": 2, "reason": "Role access check"},
        )

    assert list_response.status_code == 200
    assert update_response.status_code == 200
    assert adjustment_response.status_code == 201
    database.refresh(inventory)
    assert inventory.quantity == 8
