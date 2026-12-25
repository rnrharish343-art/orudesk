from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import BusinessRole, get_business_membership, require_roles
from app.models.business_member import BusinessMember
from app.models.customer import Customer
from app.schemas.customer import CustomerCreate, CustomerResponse, CustomerUpdate


router = APIRouter(
    prefix="/businesses/{business_id}/customers",
    tags=["customers"],
)

_PHONE_UNIQUE_CONSTRAINT = "uq_customers_business_id_phone"


def _database_error(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=detail,
    )


def _duplicate_phone_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="A customer with this phone number already exists",
    )


def _is_phone_unique_violation(error: IntegrityError) -> bool:
    diagnostic = getattr(error.orig, "diag", None)
    if getattr(diagnostic, "constraint_name", None) == _PHONE_UNIQUE_CONSTRAINT:
        return True

    return str(error.orig) == (
        "UNIQUE constraint failed: customers.business_id, customers.phone"
    )


def _get_business_customer(
    db: Session,
    business_id: UUID,
    customer_id: UUID,
) -> Customer | None:
    return db.scalar(
        select(Customer).where(
            Customer.business_id == business_id,
            Customer.id == customer_id,
        )
    )


def _phone_exists(
    db: Session,
    business_id: UUID,
    phone: str,
    *,
    excluding_customer_id: UUID | None = None,
) -> bool:
    statement = select(Customer.id).where(
        Customer.business_id == business_id,
        Customer.phone == phone,
    )
    if excluding_customer_id is not None:
        statement = statement.where(Customer.id != excluding_customer_id)
    return db.scalar(statement) is not None


@router.post(
    "",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_customer(
    customer_data: CustomerCreate,
    membership: BusinessMember = Depends(
        require_roles(BusinessRole.OWNER, BusinessRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> CustomerResponse:
    customer = Customer(
        business_id=membership.business_id,
        name=customer_data.name,
        phone=customer_data.phone,
        email=customer_data.email,
    )

    try:
        if customer.phone is not None and _phone_exists(
            db,
            membership.business_id,
            customer.phone,
        ):
            raise _duplicate_phone_error()

        db.add(customer)
        db.flush()
        db.refresh(customer)
        response = CustomerResponse.model_validate(customer)
        db.commit()
        return response
    except IntegrityError as error:
        db.rollback()
        if _is_phone_unique_violation(error):
            raise _duplicate_phone_error() from error
        raise _database_error("Unable to create customer") from error
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to create customer") from error


@router.get("", response_model=list[CustomerResponse])
def list_customers(
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> list[CustomerResponse]:
    statement = (
        select(Customer)
        .where(Customer.business_id == membership.business_id)
        .order_by(Customer.created_at.desc(), Customer.id.desc())
    )

    try:
        customers = db.scalars(statement).all()
    except SQLAlchemyError as error:
        raise _database_error("Unable to retrieve customers") from error

    return [CustomerResponse.model_validate(customer) for customer in customers]


@router.get("/{customer_id}", response_model=CustomerResponse)
def get_customer(
    customer_id: UUID,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> CustomerResponse:
    try:
        customer = _get_business_customer(
            db,
            membership.business_id,
            customer_id,
        )
    except SQLAlchemyError as error:
        raise _database_error("Unable to retrieve customer") from error

    if customer is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Customer not found",
        )

    return CustomerResponse.model_validate(customer)


@router.patch("/{customer_id}", response_model=CustomerResponse)
def update_customer(
    customer_id: UUID,
    customer_data: CustomerUpdate,
    membership: BusinessMember = Depends(
        require_roles(BusinessRole.OWNER, BusinessRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> CustomerResponse:
    changes = customer_data.model_dump(exclude_unset=True)

    try:
        customer = _get_business_customer(
            db,
            membership.business_id,
            customer_id,
        )
        if customer is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Customer not found",
            )

        phone = changes.get("phone")
        if phone is not None and _phone_exists(
            db,
            membership.business_id,
            phone,
            excluding_customer_id=customer.id,
        ):
            raise _duplicate_phone_error()

        for field, value in changes.items():
            setattr(customer, field, value)

        db.flush()
        db.refresh(customer)
        response = CustomerResponse.model_validate(customer)
        db.commit()
        return response
    except IntegrityError as error:
        db.rollback()
        if changes.get("phone") is not None and _is_phone_unique_violation(error):
            raise _duplicate_phone_error() from error
        raise _database_error("Unable to update customer") from error
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to update customer") from error


@router.delete(
    "/{customer_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_customer(
    customer_id: UUID,
    membership: BusinessMember = Depends(
        require_roles(BusinessRole.OWNER, BusinessRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> Response:
    try:
        customer = _get_business_customer(
            db,
            membership.business_id,
            customer_id,
        )
        if customer is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Customer not found",
            )

        db.delete(customer)
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to delete customer") from error

    return Response(status_code=status.HTTP_204_NO_CONTENT)
