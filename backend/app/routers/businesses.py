from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import BusinessRole, get_business_membership
from app.models.business import Business
from app.models.business_member import BusinessMember
from app.schemas.business import BusinessCreate, BusinessResponse
from app.security import CurrentUser, get_current_user


router = APIRouter(prefix="/businesses", tags=["businesses"])


def _business_response(business: Business, role: str) -> BusinessResponse:
    return BusinessResponse(
        id=business.id,
        name=business.name,
        business_type=business.business_type,
        description=business.description,
        created_at=business.created_at,
        updated_at=business.updated_at,
        role=role,
    )


@router.post(
    "",
    response_model=BusinessResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_business(
    business_data: BusinessCreate,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessResponse:
    business = Business(
        name=business_data.name,
        business_type=business_data.business_type,
        description=business_data.description,
    )
    try:
        db.add(business)
        db.flush()
        membership = BusinessMember(
            business_id=business.id,
            user_id=current_user.user_id,
            role=BusinessRole.OWNER.value,
        )
        db.add(membership)
        db.flush()
        db.refresh(business)
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create business",
        ) from error

    return _business_response(business, membership.role)


@router.get("", response_model=list[BusinessResponse])
def list_businesses(
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[BusinessResponse]:
    statement = (
        select(Business, BusinessMember.role)
        .join(BusinessMember, BusinessMember.business_id == Business.id)
        .where(BusinessMember.user_id == current_user.user_id)
        .order_by(Business.created_at, Business.id)
    )

    try:
        rows = db.execute(statement).all()
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve businesses",
        ) from error

    return [_business_response(business, role) for business, role in rows]


@router.get("/{business_id}", response_model=BusinessResponse)
def get_business(
    business_id: UUID,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> BusinessResponse:
    try:
        business = db.scalar(
            select(Business).where(Business.id == membership.business_id)
        )
    except SQLAlchemyError as error:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to retrieve business",
        ) from error

    if business is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Business not found",
        )

    return _business_response(business, membership.role)
