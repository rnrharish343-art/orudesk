from uuid import UUID, uuid4

import pytest
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.dependencies import BusinessRole, get_business_membership, require_roles
from app.models import Base, Business, BusinessMember, Product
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


def create_business_data(db: Session):
    business_one_id = uuid4()
    business_two_id = uuid4()
    owner_id = uuid4()
    admin_id = uuid4()
    member_id = uuid4()
    outside_user_id = uuid4()

    db.add_all(
        [
            Business(
                id=business_one_id,
                name="Business One",
                business_type="retail",
            ),
            Business(
                id=business_two_id,
                name="Business Two",
                business_type="retail",
            ),
            BusinessMember(
                id=uuid4(),
                business_id=business_one_id,
                user_id=owner_id,
                role=BusinessRole.OWNER.value,
            ),
            BusinessMember(
                id=uuid4(),
                business_id=business_one_id,
                user_id=admin_id,
                role=BusinessRole.ADMIN.value,
            ),
            BusinessMember(
                id=uuid4(),
                business_id=business_one_id,
                user_id=member_id,
                role=BusinessRole.MEMBER.value,
            ),
            BusinessMember(
                id=uuid4(),
                business_id=business_two_id,
                user_id=owner_id,
                role=BusinessRole.OWNER.value,
            ),
            Product(
                id=uuid4(),
                business_id=business_one_id,
                name="Business One product",
            ),
            Product(
                id=uuid4(),
                business_id=business_two_id,
                name="Business Two product",
            ),
        ]
    )
    db.commit()
    return {
        "business_one_id": business_one_id,
        "business_two_id": business_two_id,
        "owner_id": owner_id,
        "admin_id": admin_id,
        "member_id": member_id,
        "outside_user_id": outside_user_id,
        "business_two_product_id": db.scalar(
            select(Product.id).where(Product.business_id == business_two_id)
        ),
    }


def create_test_app(db: Session, user_id):
    app = FastAPI()
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(user_id=user_id)

    @app.get("/businesses/{business_id}/products")
    def list_products(
        membership: BusinessMember = Depends(get_business_membership),
        session: Session = Depends(get_db),
    ):
        products = session.scalars(
            select(Product).where(Product.business_id == membership.business_id)
        )
        return [product.name for product in products]

    @app.get("/businesses/{business_id}/products/{product_id}")
    def get_product(
        product_id: UUID,
        membership: BusinessMember = Depends(get_business_membership),
        session: Session = Depends(get_db),
    ):
        product = session.scalar(
            select(Product).where(
                Product.id == product_id,
                Product.business_id == membership.business_id,
            )
        )
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )
        return {"name": product.name}

    @app.get("/businesses/{business_id}/member")
    def member_action(
        membership: BusinessMember = Depends(
            require_roles(
                BusinessRole.OWNER,
                BusinessRole.ADMIN,
                BusinessRole.MEMBER,
            )
        ),
    ):
        return {"role": membership.role}

    @app.get("/businesses/{business_id}/admin")
    def admin_action(
        membership: BusinessMember = Depends(
            require_roles(BusinessRole.OWNER, BusinessRole.ADMIN)
        ),
    ):
        return {"role": membership.role}

    @app.get("/businesses/{business_id}/owner")
    def owner_action(
        membership: BusinessMember = Depends(require_roles(BusinessRole.OWNER)),
    ):
        return {"role": membership.role}

    return app


def test_membership_is_checked_for_the_requested_business(database):
    data = create_business_data(database)
    client = TestClient(create_test_app(database, data["outside_user_id"]))

    response = client.get(f"/businesses/{data['business_one_id']}/products")

    assert response.status_code == 403


def test_member_cannot_access_another_business_records(database):
    data = create_business_data(database)
    client = TestClient(create_test_app(database, data["member_id"]))

    response = client.get(
        f"/businesses/{data['business_two_id']}/products"
    )

    assert response.status_code == 403


def test_resource_lookup_is_scoped_to_the_requested_business(database):
    data = create_business_data(database)
    client = TestClient(create_test_app(database, data["owner_id"]))

    response = client.get(
        f"/businesses/{data['business_one_id']}/products/"
        f"{data['business_two_product_id']}"
    )

    assert response.status_code == 404


def test_user_with_multiple_businesses_gets_only_requested_business_records(database):
    data = create_business_data(database)
    client = TestClient(create_test_app(database, data["owner_id"]))

    first_response = client.get(
        f"/businesses/{data['business_one_id']}/products"
    )
    second_response = client.get(
        f"/businesses/{data['business_two_id']}/products"
    )

    assert first_response.status_code == 200
    assert first_response.json() == ["Business One product"]
    assert second_response.status_code == 200
    assert second_response.json() == ["Business Two product"]


@pytest.mark.parametrize(
    ("user_key", "endpoint", "expected_status"),
    [
        ("owner_id", "admin", 200),
        ("owner_id", "owner", 200),
        ("admin_id", "admin", 200),
        ("admin_id", "owner", 403),
        ("member_id", "admin", 403),
        ("member_id", "owner", 403),
    ],
)
def test_business_role_permissions(database, user_key, endpoint, expected_status):
    data = create_business_data(database)
    client = TestClient(create_test_app(database, data[user_key]))

    response = client.get(
        f"/businesses/{data['business_one_id']}/{endpoint}"
    )

    assert response.status_code == expected_status


def test_member_role_can_access_member_endpoint(database):
    data = create_business_data(database)
    client = TestClient(create_test_app(database, data["member_id"]))

    response = client.get(f"/businesses/{data['business_one_id']}/member")

    assert response.status_code == 200
    assert response.json() == {"role": BusinessRole.MEMBER.value}
