from collections.abc import Callable
from enum import StrEnum
from uuid import UUID

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.business_member import BusinessMember
from app.security import CurrentUser, get_current_user


class BusinessRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


def get_business_membership(
    business_id: UUID,
    current_user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BusinessMember:
    membership = db.scalar(
        select(BusinessMember).where(
            BusinessMember.business_id == business_id,
            BusinessMember.user_id == current_user.user_id,
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not a member of this business",
        )

    return membership


def require_roles(*allowed_roles: BusinessRole) -> Callable[..., BusinessMember]:
    if not allowed_roles:
        raise ValueError("At least one business role must be allowed")

    allowed_role_values = {role.value for role in allowed_roles}

    def check_role(
        membership: BusinessMember = Depends(get_business_membership),
    ) -> BusinessMember:
        if membership.role not in allowed_role_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your business role does not allow this action",
            )
        return membership

    return check_role
