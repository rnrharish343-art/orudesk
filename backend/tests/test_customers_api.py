import sqlite3
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.dependencies import BusinessRole
from app.models import (
    Base,
    Business,
    BusinessMember,
    Customer,
    Order,
    OrderItem,
)
from app.routers.customers import router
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
    db: Session,
    *,
    user_id: UUID,
    name: str = "Test business",
    role: str = BusinessRole.OWNER.value,
) -> Business:
    business = Business(
        id=uuid4(),
        name=name,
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


def add_customer(
    db: Session,
    business_id: UUID,
    *,
    name: str = "Existing customer",
    phone: str | None = None,
    email: str | None = None,
) -> Customer:
    customer = Customer(
        id=uuid4(),
        business_id=business_id,
        name=name,
        phone=phone,
        email=email,
    )
    db.add(customer)
    db.commit()
    return customer


def test_create_customer_successfully(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/customers",
            json={
                "name": "  Ada Lovelace  ",
                "phone": " 555-0100 ",
                "email": " ada@example.com ",
            },
        )

    assert response.status_code == 201
    data = response.json()
    assert data["business_id"] == str(business.id)
    assert data["name"] == "Ada Lovelace"
    assert data["phone"] == "555-0100"
    assert data["email"] == "ada@example.com"
    assert data["created_at"]
    assert data["updated_at"]


def test_create_customer_without_optional_contact_fields(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/customers",
            json={"name": "Guest"},
        )

    assert response.status_code == 201
    assert response.json()["phone"] is None
    assert response.json()["email"] is None


def test_duplicate_phone_in_business_returns_conflict(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)
    add_customer(database, business.id, phone="555-0100")

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/customers",
            json={"name": "Duplicate", "phone": "555-0100"},
        )

    assert response.status_code == 409
    assert "555-0100" not in response.text


def test_same_phone_can_be_used_in_different_businesses(database):
    user_id = uuid4()
    business_a = add_business(database, user_id=user_id, name="Business A")
    business_b = add_business(database, user_id=user_id, name="Business B")

    with create_client(database, user_id) as client:
        response_a = client.post(
            f"/businesses/{business_a.id}/customers",
            json={"name": "Customer A", "phone": "555-0100"},
        )
        response_b = client.post(
            f"/businesses/{business_b.id}/customers",
            json={"name": "Customer B", "phone": "555-0100"},
        )

    assert response_a.status_code == 201
    assert response_b.status_code == 201


def test_list_customers_is_scoped_to_authorized_business(database):
    user_id = uuid4()
    business_a = add_business(database, user_id=user_id, name="Business A")
    business_b = add_business(database, user_id=uuid4(), name="Business B")
    own_customer = add_customer(database, business_a.id, name="Own customer")
    add_customer(database, business_b.id, name="Other customer")

    with create_client(database, user_id) as client:
        response = client.get(f"/businesses/{business_a.id}/customers")

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [str(own_customer.id)]


def test_get_existing_customer(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)
    customer = add_customer(database, business.id)

    with create_client(database, user_id) as client:
        response = client.get(
            f"/businesses/{business.id}/customers/{customer.id}"
        )

    assert response.status_code == 200
    assert response.json()["id"] == str(customer.id)


def test_customer_from_another_business_is_hidden_for_get_update_and_delete(database):
    user_id = uuid4()
    own_business = add_business(database, user_id=user_id, name="Own business")
    other_business = add_business(
        database,
        user_id=uuid4(),
        name="Other business",
    )
    other_customer = add_customer(database, other_business.id)

    with create_client(database, user_id) as client:
        get_response = client.get(
            f"/businesses/{own_business.id}/customers/{other_customer.id}"
        )
        update_response = client.patch(
            f"/businesses/{own_business.id}/customers/{other_customer.id}",
            json={"name": "Unauthorized"},
        )
        delete_response = client.delete(
            f"/businesses/{own_business.id}/customers/{other_customer.id}"
        )

    assert get_response.status_code == 404
    assert update_response.status_code == 404
    assert delete_response.status_code == 404
    assert database.get(Customer, other_customer.id) is not None


def test_update_customer_name(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)
    customer = add_customer(database, business.id)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/customers/{customer.id}",
            json={"name": "Updated name"},
        )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated name"


def test_update_customer_phone_and_email(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)
    customer = add_customer(database, business.id)

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/customers/{customer.id}",
            json={"phone": "555-0110", "email": "new@example.com"},
        )

    assert response.status_code == 200
    assert response.json()["phone"] == "555-0110"
    assert response.json()["email"] == "new@example.com"


def test_update_explicit_null_clears_phone_and_email(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)
    customer = add_customer(
        database,
        business.id,
        phone="555-0100",
        email="old@example.com",
    )

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/customers/{customer.id}",
            json={"phone": None, "email": None},
        )

    assert response.status_code == 200
    assert response.json()["phone"] is None
    assert response.json()["email"] is None


def test_update_omitted_fields_remain_unchanged(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)
    customer = add_customer(
        database,
        business.id,
        phone="555-0100",
        email="old@example.com",
    )

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/customers/{customer.id}",
            json={"name": "Changed name"},
        )

    assert response.status_code == 200
    assert response.json()["name"] == "Changed name"
    assert response.json()["phone"] == "555-0100"
    assert response.json()["email"] == "old@example.com"


def test_update_duplicate_phone_returns_conflict(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)
    add_customer(database, business.id, phone="555-0100")
    customer_to_update = add_customer(
        database,
        business.id,
        phone="555-0200",
    )

    with create_client(database, user_id) as client:
        response = client.patch(
            f"/businesses/{business.id}/customers/{customer_to_update.id}",
            json={"phone": "555-0100"},
        )

    assert response.status_code == 409
    assert database.get(Customer, customer_to_update.id).phone == "555-0200"


def test_customer_phone_unique_race_returns_conflict_and_rolls_back(
    database,
    monkeypatch,
):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)
    original_rollback = database.rollback
    original_flush = database.flush
    rollback_called = False

    def fail_flush(*args, **kwargs):
        if any(isinstance(item, Customer) for item in database.new):
            raise IntegrityError(
                "INSERT INTO customers",
                {},
                sqlite3.IntegrityError(
                    "UNIQUE constraint failed: customers.business_id, customers.phone"
                ),
            )
        return original_flush(*args, **kwargs)

    def track_rollback():
        nonlocal rollback_called
        rollback_called = True
        original_rollback()

    monkeypatch.setattr(database, "flush", fail_flush)
    monkeypatch.setattr(database, "rollback", track_rollback)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/customers",
            json={"name": "Race", "phone": "555-0100"},
        )

    assert response.status_code == 409
    assert rollback_called
    assert "UNIQUE constraint failed" not in response.text


def test_delete_customer_preserves_order_and_item_snapshots(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)
    customer = add_customer(
        database,
        business.id,
        name="Registered name",
        phone="555-0100",
    )
    order = Order(
        id=uuid4(),
        business_id=business.id,
        customer_id=customer.id,
        order_number="ORDER-1",
        customer_name="Historical name",
        customer_phone="Historical phone",
        payment_method="cash",
    )
    order_item = OrderItem(
        id=uuid4(),
        order_id=order.id,
        variant_id=None,
        product_name="Historical product",
        variant_name="Historical variant",
        quantity=1,
        unit_price=10,
        line_total=10,
    )
    database.add_all([order, order_item])
    database.commit()

    with create_client(database, user_id) as client:
        response = client.delete(
            f"/businesses/{business.id}/customers/{customer.id}"
        )

    assert response.status_code == 204
    assert response.content == b""
    database.expire_all()
    assert database.get(Customer, customer.id) is None
    preserved_order = database.get(Order, order.id)
    assert preserved_order is not None
    assert preserved_order.customer_id is None
    assert preserved_order.customer_name == "Historical name"
    assert preserved_order.customer_phone == "Historical phone"
    preserved_item = database.get(OrderItem, order_item.id)
    assert preserved_item is not None
    assert preserved_item.product_name == "Historical product"
    assert preserved_item.variant_name == "Historical variant"


def test_unauthenticated_request_is_rejected(database):
    business = add_business(database, user_id=uuid4())

    with create_client(database) as client:
        response = client.get(f"/businesses/{business.id}/customers")

    assert response.status_code == 401


def test_non_member_cannot_access_business_customers(database):
    business = add_business(database, user_id=uuid4())

    with create_client(database, uuid4()) as client:
        response = client.get(f"/businesses/{business.id}/customers")

    assert response.status_code == 403


def test_business_member_cannot_access_another_business(database):
    user_id = uuid4()
    own_business = add_business(database, user_id=user_id, name="Own business")
    other_business = add_business(
        database,
        user_id=uuid4(),
        name="Other business",
    )

    with create_client(database, user_id) as client:
        response = client.get(f"/businesses/{other_business.id}/customers")

    assert response.status_code == 403
    assert own_business.id != other_business.id


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"name": "   "},
        {"name": "A" * 256},
        {"name": "Valid", "phone": "1" * 51},
        {"name": "Valid", "email": "not-an-email"},
    ],
)
def test_invalid_customer_data_returns_unprocessable_entity(database, payload):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/customers",
            json=payload,
        )

    assert response.status_code == 422


def test_unexpected_customer_fields_are_rejected(database):
    user_id = uuid4()
    business = add_business(database, user_id=user_id)

    with create_client(database, user_id) as client:
        response = client.post(
            f"/businesses/{business.id}/customers",
            json={
                "name": "Customer",
                "business_id": str(uuid4()),
            },
        )

    assert response.status_code == 422


def test_customers_router_is_registered_on_main_app():
    from app.main import app

    assert "/businesses/{business_id}/customers" in app.openapi()["paths"]


@pytest.mark.parametrize(
    ("role", "create_status", "update_status", "delete_status"),
    [
        ("owner", 201, 200, 204),
        ("admin", 201, 200, 204),
        ("member", 403, 403, 403),
    ],
)
def test_customer_mutations_require_owner_or_admin(
    database, role, create_status, update_status, delete_status
):
    user_id = uuid4()
    business = add_business(database, user_id=user_id, role=role)
    customer = add_customer(database, business.id)

    with create_client(database, user_id) as client:
        list_response = client.get(f"/businesses/{business.id}/customers")
        create_response = client.post(
            f"/businesses/{business.id}/customers",
            json={"name": "New role customer"},
        )
        update_response = client.patch(
            f"/businesses/{business.id}/customers/{customer.id}",
            json={"name": "Updated role customer"},
        )
        delete_response = client.delete(
            f"/businesses/{business.id}/customers/{customer.id}"
        )

    assert list_response.status_code == 200
    assert create_response.status_code == create_status
    assert update_response.status_code == update_status
    assert delete_response.status_code == delete_status
    created_customer = database.scalar(
        select(Customer).where(
            Customer.business_id == business.id,
            Customer.name == "New role customer",
        )
    )
    existing_customer = database.get(Customer, customer.id)
    if role == "member":
        assert created_customer is None
        assert existing_customer is not None
        assert existing_customer.name == "Existing customer"
    else:
        assert created_customer is not None
        assert existing_customer is None
