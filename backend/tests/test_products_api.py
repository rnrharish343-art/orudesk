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
    Inventory,
    InventoryAdjustment,
    Product,
    ProductVariant,
)
from app.routers.products import _get_business_product, router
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


def create_client(db: Session, user_id=None) -> TestClient:
    test_app = FastAPI()
    test_app.include_router(router)
    test_app.dependency_overrides[get_db] = lambda: db

    if user_id is not None:
        test_app.dependency_overrides[get_current_user] = lambda: CurrentUser(
            user_id=user_id
        )

    return TestClient(test_app)


def add_business(db: Session, user_id, *, role: str = "owner"):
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


def add_product(db: Session, business_id, name: str):
    product = Product(
        id=uuid4(),
        business_id=business_id,
        name=name,
    )
    db.add(product)
    db.commit()
    return product


def add_products(db: Session, business_id, count: int) -> list[Product]:
    products = [
        Product(id=uuid4(), business_id=business_id, name=f"Product {index}")
        for index in range(count)
    ]
    db.add_all(products)
    db.commit()
    return products


@pytest.mark.parametrize("method", ["get", "post"])
def test_unauthenticated_user_cannot_access_products(database, method):
    business_id = uuid4()
    with create_client(database) as client:
        if method == "get":
            response = client.get(f"/businesses/{business_id}/products")
        else:
            response = client.post(
                f"/businesses/{business_id}/products",
                json={"name": "Product"},
            )

    assert response.status_code == 401


def test_product_creation_includes_variants_and_uses_membership_business(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    payload = {
        "name": "  Chair  ",
        "description": "  Wooden chair  ",
        "category": "  Furniture ",
        "variants": [
            {
                "name": "  Walnut  ",
                "sku": "  CH-WALNUT ",
                "attributes": {"color": "walnut"},
                "price": "49.95",
            }
        ],
    }

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/products",
            json=payload,
        )

    assert response.status_code == 201
    data = response.json()
    assert data["business_id"] == str(business.id)
    assert data["name"] == "Chair"
    assert data["description"] == "Wooden chair"
    assert data["category"] == "Furniture"
    assert data["is_active"] is True
    assert len(data["variants"]) == 1
    assert data["variants"][0]["name"] == "Walnut"
    assert data["variants"][0]["sku"] == "CH-WALNUT"
    assert data["variants"][0]["attributes"] == {"color": "walnut"}
    assert Decimal(data["variants"][0]["price"]) == Decimal("49.95")

    product = database.get(Product, UUID(data["id"]))
    assert product is not None
    assert product.business_id == business.id
    variant = database.scalar(
        select(ProductVariant).where(ProductVariant.product_id == product.id)
    )
    assert variant is not None
    assert variant.price == Decimal("49.95")


@pytest.mark.parametrize(
    ("role", "is_active", "include_is_active", "expected_status"),
    [
        ("owner", True, True, 201),
        ("owner", False, True, 201),
        ("admin", True, True, 201),
        ("admin", False, True, 201),
        ("member", True, False, 201),
        ("member", True, True, 201),
        ("member", False, True, 403),
    ],
)
def test_product_creation_active_state_permissions(
    database,
    role,
    is_active,
    include_is_active,
    expected_status,
):
    user_id = uuid4()
    business = add_business(database, user_id, role=role)
    payload = {
        "name": "Role-controlled product",
        "variants": [{"name": "Standard", "price": "10.00"}],
    }
    if include_is_active:
        payload["is_active"] = is_active

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/products",
            json=payload,
        )

    assert response.status_code == expected_status
    if expected_status == 403:
        assert database.scalar(select(Product.id)) is None
        assert database.scalar(select(ProductVariant.id)) is None
    else:
        assert response.json()["is_active"] is is_active
        product = database.get(Product, UUID(response.json()["id"]))
        assert product is not None
        assert product.is_active is is_active


def test_product_listing_is_paginated_and_scoped_to_selected_business(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    other_business = add_business(database, uuid4())
    own_product = add_product(database, business.id, "Own product")
    add_product(database, other_business.id, "Other product")

    with create_client(database, user_id) as client:
        response = client.get(f"/businesses/{business.id}/products")

    assert response.status_code == 200
    data = response.json()
    assert data["page"] == 1
    assert data["page_size"] == 20
    assert data["total"] == 1
    assert [item["id"] for item in data["items"]] == [str(own_product.id)]


def test_product_listing_paginates_with_stable_order_and_total(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    add_products(database, business.id, 23)
    expected_products = database.scalars(
        select(Product)
        .where(Product.business_id == business.id)
        .order_by(Product.created_at, Product.id)
    ).all()

    with create_client(database, user_id) as client:
        default_response = client.get(f"/businesses/{business.id}/products")
        first_page = client.get(
            f"/businesses/{business.id}/products?page=1&page_size=7"
        )
        second_page = client.get(
            f"/businesses/{business.id}/products?page=2&page_size=7"
        )
        last_page = client.get(
            f"/businesses/{business.id}/products?page=5&page_size=7"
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
    ] == [str(product.id) for product in expected_products[:14]]
    assert last_page.json() == {
        "items": [],
        "page": 5,
        "page_size": 7,
        "total": 23,
    }


def test_product_listing_accepts_maximum_page_size(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    add_products(database, business.id, 101)

    with create_client(database, user_id) as client:
        response = client.get(
            f"/businesses/{business.id}/products?page_size=100"
        )

    assert response.status_code == 200
    assert response.json()["page_size"] == 100
    assert response.json()["total"] == 101
    assert len(response.json()["items"]) == 100


@pytest.mark.parametrize("query", ["page=0", "page_size=0", "page_size=101"])
def test_product_listing_rejects_invalid_pagination(database, query):
    user_id = uuid4()
    business = add_business(database, user_id)

    with create_client(database, user_id) as client:
        response = client.get(f"/businesses/{business.id}/products?{query}")

    assert response.status_code == 422


def test_product_listing_excludes_archived_unless_requested(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    active_product = add_product(database, business.id, "Active product")
    archived_product = add_product(database, business.id, "Archived product")

    with create_client(database, user_id) as client:
        archive_response = client.delete(
            f"/businesses/{business.id}/products/{archived_product.id}"
        )
        active_response = client.get(f"/businesses/{business.id}/products")
        all_response = client.get(
            f"/businesses/{business.id}/products?include_archived=true"
        )

    assert archive_response.status_code == 200
    assert [item["id"] for item in active_response.json()["items"]] == [
        str(active_product.id)
    ]
    assert active_response.json()["total"] == 1
    assert {
        item["id"] for item in all_response.json()["items"]
    } == {str(active_product.id), str(archived_product.id)}
    assert all_response.json()["total"] == 2


def test_product_retrieval_returns_product_and_variant(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    product = add_product(database, business.id, "Table")
    variant = ProductVariant(
        id=uuid4(),
        product_id=product.id,
        name="Oak",
        sku=None,
        attributes={"finish": "natural"},
        price=Decimal("125.00"),
    )
    database.add(variant)
    database.commit()

    with create_client(database, user_id) as client:
        response = client.get(
            f"/businesses/{business.id}/products/{product.id}"
        )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == str(product.id)
    assert data["variants"][0]["id"] == str(variant.id)
    assert Decimal(data["variants"][0]["price"]) == Decimal("125.00")


def test_product_update_trims_fields_and_returns_updated_product(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    product = add_product(database, business.id, "Old name")

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/products/{product.id}",
            json={"name": "  Updated name  ", "category": "  Seating "},
        )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated name"
    assert response.json()["category"] == "Seating"


def test_product_delete_archives_and_preserves_catalog_and_inventory_history(
    database,
):
    user_id = uuid4()
    business = add_business(database, user_id)
    product = add_product(database, business.id, "Archive me")
    variant = ProductVariant(
        id=uuid4(),
        product_id=product.id,
        name="Standard",
        price=Decimal("12.00"),
    )
    database.add(variant)
    database.flush()
    inventory = Inventory(id=uuid4(), variant_id=variant.id, quantity=8)
    database.add(inventory)
    database.flush()
    adjustment = InventoryAdjustment(
        id=uuid4(),
        inventory_id=inventory.id,
        quantity_before=5,
        quantity_after=8,
        quantity_delta=3,
        reason="Restock",
        adjusted_by=user_id,
    )
    database.add(adjustment)
    database.commit()

    with create_client(database, user_id) as client:
        response = client.delete(
            f"/businesses/{business.id}/products/{product.id}"
        )
        get_response = client.get(
            f"/businesses/{business.id}/products/{product.id}"
        )
        list_response = client.get(f"/businesses/{business.id}/products")
        archived_list_response = client.get(
            f"/businesses/{business.id}/products?include_archived=true"
        )

    assert response.status_code == 200
    assert response.json()["is_active"] is False
    assert get_response.status_code == 200
    assert get_response.json()["is_active"] is False
    assert list_response.json()["items"] == []
    assert list_response.json()["total"] == 0
    assert [item["id"] for item in archived_list_response.json()["items"]] == [
        str(product.id)
    ]
    database.expire_all()
    assert database.get(Product, product.id) is not None
    assert database.get(ProductVariant, variant.id) is not None
    assert database.get(Inventory, inventory.id) is not None
    assert database.get(InventoryAdjustment, adjustment.id) is not None


def test_product_archive_lookup_locks_only_the_product_row():
    class CapturingSession:
        statement = None

        def scalar(self, statement):
            self.statement = statement
            return None

    db = CapturingSession()
    _get_business_product(db, uuid4(), uuid4(), lock=True)
    sql = str(db.statement.compile(dialect=postgresql.dialect()))

    assert "WHERE public.products.business_id" in sql
    assert "FOR UPDATE OF products" in sql


def test_archived_product_can_be_restored_with_patch(database):
    user_id = uuid4()
    business = add_business(database, user_id)
    product = add_product(database, business.id, "Restorable")

    with create_client(database, user_id) as client:
        archive_response = client.delete(
            f"/businesses/{business.id}/products/{product.id}"
        )
        restore_response = client.patch(
            f"/businesses/{business.id}/products/{product.id}",
            json={"is_active": True},
        )

    assert archive_response.status_code == 200
    assert archive_response.json()["is_active"] is False
    assert restore_response.status_code == 200
    assert restore_response.json()["is_active"] is True
    database.refresh(product)
    assert product.is_active is True


@pytest.mark.parametrize(
    "payload",
    [
        {"name": " "},
        {"name": "Chair", "variants": [{"name": "Basic", "price": "-0.01"}]},
        {"name": "Chair", "business_id": str(uuid4())},
        {
            "name": "Chair",
            "variants": [
                {"name": "Basic", "price": "1.00", "user_id": str(uuid4())}
            ],
        },
    ],
)
def test_invalid_product_or_variant_input_is_rejected(database, payload):
    user_id = uuid4()
    business = add_business(database, user_id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/products",
            json=payload,
        )

    assert response.status_code == 422
    assert database.scalar(select(Product.id)) is None


def test_member_cannot_access_products_in_another_business(database):
    user_id = uuid4()
    own_business = add_business(database, user_id)
    other_business = add_business(database, uuid4())
    add_product(database, other_business.id, "Private product")

    with create_client(database, user_id) as client:
        response = client.get(
            f"/businesses/{other_business.id}/products"
        )

    assert response.status_code == 403
    assert own_business.id != other_business.id


@pytest.mark.parametrize(
    ("role", "archive_status"),
    [("owner", 200), ("admin", 200), ("member", 403)],
)
def test_product_permissions_follow_business_role(database, role, archive_status):
    user_id = uuid4()
    business = add_business(database, user_id, role=role)

    with create_client(database, user_id) as client:
        create_response = client.post(
            f"/businesses/{business.id}/products",
            json={"name": "Role-controlled product"},
        )
        product_id = create_response.json()["id"]
        created_product = database.get(Product, UUID(product_id))
        assert created_product is not None
        assert created_product.name == "Role-controlled product"
        assert created_product.business_id == business.id

        list_response = client.get(f"/businesses/{business.id}/products")
        update_response = client.patch(
            f"/businesses/{business.id}/products/{product_id}",
            json={"name": "Updated by member", "description": "Member edit"},
        )
        updated_product = database.get(Product, UUID(product_id))
        assert updated_product is not None
        assert updated_product.name == "Updated by member"
        assert updated_product.description == "Member edit"
        assert updated_product.business_id == business.id

        delete_response = client.delete(
            f"/businesses/{business.id}/products/{product_id}"
        )

    assert create_response.status_code == 201
    assert list_response.status_code == 200
    assert update_response.status_code == 200
    assert delete_response.status_code == archive_status

    database.expire_all()
    product = database.get(Product, UUID(product_id))
    assert product is not None
    assert product.name == "Updated by member"
    assert product.description == "Member edit"
    assert product.business_id == business.id
    assert product.is_active is (role == "member")
    if role in {"owner", "admin"}:
        assert delete_response.json()["is_active"] is False


@pytest.mark.parametrize("role", ["owner", "admin"])
@pytest.mark.parametrize("requested_is_active", [False, True])
def test_owner_and_admin_can_change_product_active_state(
    database,
    role,
    requested_is_active,
):
    user_id = uuid4()
    business = add_business(database, user_id, role=role)
    product = add_product(database, business.id, "Lifecycle-controlled product")
    product.is_active = not requested_is_active
    database.commit()

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/products/{product.id}",
            json={"is_active": requested_is_active},
        )

    assert response.status_code == 200
    assert response.json()["is_active"] is requested_is_active
    database.refresh(product)
    assert product.is_active is requested_is_active


@pytest.mark.parametrize(
    ("initial_is_active", "requested_is_active"),
    [(True, False), (False, True)],
)
def test_member_cannot_change_product_active_state(
    database,
    initial_is_active,
    requested_is_active,
):
    user_id = uuid4()
    business = add_business(database, user_id, role="member")
    product = add_product(database, business.id, "Member-controlled product")
    product.is_active = initial_is_active
    database.commit()

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/products/{product.id}",
            json={
                "name": "Rejected member edit",
                "is_active": requested_is_active,
            },
        )

    assert response.status_code == 403
    database.refresh(product)
    assert product.name == "Member-controlled product"
    assert product.is_active is initial_is_active


def test_product_id_from_another_business_is_not_accessible(database):
    user_id = uuid4()
    own_business = add_business(database, user_id)
    other_business = add_business(database, uuid4())
    foreign_product = add_product(database, other_business.id, "Private product")

    with create_client(database, user_id) as client:
        response = client.get(
            f"/businesses/{own_business.id}/products/{foreign_product.id}"
        )

    assert response.status_code == 404


def test_failed_product_creation_rolls_back_product_and_variants(
    database,
    monkeypatch,
):
    user_id = uuid4()
    business = add_business(database, user_id)

    def fail_commit():
        raise SQLAlchemyError("simulated database failure")

    monkeypatch.setattr(database, "commit", fail_commit)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/products",
            json={
                "name": "Table",
                "variants": [{"name": "Oak", "price": "125.00"}],
            },
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "Unable to create product"
    assert database.scalar(select(Product.id)) is None
    assert database.scalar(select(ProductVariant.id)) is None
