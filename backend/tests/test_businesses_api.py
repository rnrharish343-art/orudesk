from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.dependencies import BusinessRole
from app.models import Base, Business, BusinessMember
from app.routers.businesses import router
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
    name: str,
    user_id: UUID,
    role: str = BusinessRole.OWNER.value,
) -> Business:
    business = Business(
        id=uuid4(),
        name=name,
        business_type="retail",
        description=None,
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


def test_unauthenticated_user_cannot_create_business(database):
    with create_client(database) as client:
        response = client.post(
            "/businesses",
            json={"name": "Acme", "business_type": "retail"},
        )

    assert response.status_code == 401
    assert database.scalar(select(Business.id)) is None


def test_authenticated_user_can_create_business_and_becomes_owner(database):
    user_id = uuid4()

    with create_client(database, user_id) as client:
        response = client.post(
            "/businesses",
            json={
                "name": "Acme",
                "business_type": "retail",
                "description": "A test business",
            },
        )

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Acme"
    assert data["business_type"] == "retail"
    assert data["description"] == "A test business"
    assert data["role"] == BusinessRole.OWNER.value
    assert data["id"]
    assert data["created_at"]
    assert data["updated_at"]

    membership = database.scalar(
        select(BusinessMember).where(
            BusinessMember.business_id == UUID(data["id"]),
            BusinessMember.user_id == user_id,
        )
    )
    assert membership is not None
    assert membership.role == BusinessRole.OWNER.value


def test_failed_owner_membership_insert_rolls_back_business(
    database,
    monkeypatch,
):
    user_id = uuid4()
    original_flush = database.flush
    flush_count = 0

    def fail_membership_flush(*args, **kwargs):
        nonlocal flush_count
        flush_count += 1
        if flush_count == 2:
            raise SQLAlchemyError("simulated database failure")
        return original_flush(*args, **kwargs)

    monkeypatch.setattr(database, "flush", fail_membership_flush)

    with create_client(database, user_id) as client:
        response = client.post(
            "/businesses",
            json={"name": "Acme", "business_type": "retail"},
        )

    assert response.status_code == 500
    assert response.json()["detail"] == "Unable to create business"
    assert database.scalar(select(Business.id)) is None


def test_list_businesses_returns_only_the_authenticated_users_memberships(database):
    user_id = uuid4()
    other_user_id = uuid4()
    own_business = add_business(
        database,
        name="My business",
        user_id=user_id,
        role=BusinessRole.ADMIN.value,
    )
    add_business(database, name="Other business", user_id=other_user_id)

    with create_client(database, user_id) as client:
        response = client.get("/businesses")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["id"] == str(own_business.id)
    assert data[0]["name"] == "My business"
    assert data[0]["role"] == BusinessRole.ADMIN.value


def test_member_can_retrieve_their_business(database):
    user_id = uuid4()
    business = add_business(
        database,
        name="Member business",
        user_id=user_id,
        role=BusinessRole.MEMBER.value,
    )

    with create_client(database, user_id) as client:
        response = client.get(f"/businesses/{business.id}")

    assert response.status_code == 200
    assert response.json()["id"] == str(business.id)
    assert response.json()["name"] == "Member business"
    assert response.json()["role"] == BusinessRole.MEMBER.value


def test_non_member_cannot_retrieve_business(database):
    business = add_business(database, name="Private business", user_id=uuid4())

    with create_client(database, uuid4()) as client:
        response = client.get(f"/businesses/{business.id}")

    assert response.status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"business_type": "retail"},
        {"name": "x" * 256, "business_type": "retail"},
        {"name": "Acme", "business_type": "x" * 101},
        {"name": "", "business_type": "retail"},
        {
            "name": "Acme",
            "business_type": "retail",
            "user_id": str(uuid4()),
        },
    ],
)
def test_invalid_business_input_is_rejected(database, payload):
    with create_client(database, uuid4()) as client:
        response = client.post("/businesses", json=payload)

    assert response.status_code == 422
    assert database.scalar(select(Business.id)) is None


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", " \t "),
        ("business_type", " \t "),
    ],
)
def test_whitespace_only_required_fields_are_rejected(database, field, value):
    payload = {"name": "Acme", "business_type": "retail"}
    payload[field] = value

    with create_client(database, uuid4()) as client:
        response = client.post("/businesses", json=payload)

    assert response.status_code == 422
    assert database.scalar(select(Business.id)) is None


def test_business_name_and_type_are_trimmed_before_saving(database):
    user_id = uuid4()

    with create_client(database, user_id) as client:
        response = client.post(
            "/businesses",
            json={
                "name": " \t Acme  ",
                "business_type": "  retail \t",
            },
        )

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Acme"
    assert data["business_type"] == "retail"

    business = database.get(Business, UUID(data["id"]))
    assert business is not None
    assert business.name == "Acme"
    assert business.business_type == "retail"
