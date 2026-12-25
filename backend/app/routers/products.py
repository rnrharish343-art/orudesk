from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.dependencies import BusinessRole, get_business_membership, require_roles
from app.models.business_member import BusinessMember
from app.models.product import Product, ProductVariant
from app.schemas.product import (
    ProductCreate,
    ProductListResponse,
    ProductResponse,
    ProductUpdate,
    ProductVariantResponse,
)


router = APIRouter(
    prefix="/businesses/{business_id}/products",
    tags=["products"],
)


def _product_response(product: Product) -> ProductResponse:
    return ProductResponse(
        id=product.id,
        business_id=product.business_id,
        name=product.name,
        description=product.description,
        category=product.category,
        is_active=product.is_active,
        created_at=product.created_at,
        updated_at=product.updated_at,
        variants=[
            ProductVariantResponse(
                id=variant.id,
                product_id=variant.product_id,
                name=variant.name,
                sku=variant.sku,
                attributes=variant.attributes,
                price=variant.price,
                created_at=variant.created_at,
                updated_at=variant.updated_at,
            )
            for variant in product.variants
        ],
    )


def _get_business_product(
    db: Session,
    business_id: UUID,
    product_id: UUID,
    *,
    lock: bool = False,
) -> Product | None:
    statement = (
        select(Product)
        .options(selectinload(Product.variants))
        .where(
            Product.business_id == business_id,
            Product.id == product_id,
        )
    )
    if lock:
        statement = statement.with_for_update(of=Product)
    return db.scalar(statement)


def _database_error(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=detail,
    )


@router.post(
    "",
    response_model=ProductResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_product(
    product_data: ProductCreate,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> ProductResponse:
    if (
        "is_active" in product_data.model_fields_set
        and not product_data.is_active
        and membership.role
        not in {BusinessRole.OWNER.value, BusinessRole.ADMIN.value}
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your business role does not allow creating inactive products",
        )

    product = Product(
        business_id=membership.business_id,
        name=product_data.name,
        description=product_data.description,
        category=product_data.category,
        is_active=product_data.is_active,
        variants=[
            ProductVariant(
                name=variant.name,
                sku=variant.sku,
                attributes=variant.attributes,
                price=variant.price,
            )
            for variant in product_data.variants
        ],
    )

    try:
        db.add(product)
        db.flush()
        db.refresh(product)
        for variant in product.variants:
            db.refresh(variant)
        response = _product_response(product)
        db.commit()
        return response
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to create product") from error


@router.get("", response_model=ProductListResponse)
def list_products(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    include_archived: bool = False,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> ProductListResponse:
    filters = [Product.business_id == membership.business_id]
    if not include_archived:
        filters.append(Product.is_active.is_(True))

    count_statement = select(func.count(Product.id)).where(*filters)
    statement = (
        select(Product)
        .options(selectinload(Product.variants))
        .where(*filters)
        .order_by(Product.created_at, Product.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )

    try:
        total = db.scalar(count_statement)
        products = db.scalars(statement).all()
    except SQLAlchemyError as error:
        raise _database_error("Unable to retrieve products") from error

    return ProductListResponse(
        items=[_product_response(product) for product in products],
        page=page,
        page_size=page_size,
        total=total or 0,
    )


@router.get("/{product_id}", response_model=ProductResponse)
def get_product(
    product_id: UUID,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> ProductResponse:
    try:
        product = _get_business_product(
            db,
            membership.business_id,
            product_id,
        )
    except SQLAlchemyError as error:
        raise _database_error("Unable to retrieve product") from error

    if product is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found",
        )

    return _product_response(product)


@router.patch("/{product_id}", response_model=ProductResponse)
def update_product(
    product_id: UUID,
    product_data: ProductUpdate,
    membership: BusinessMember = Depends(get_business_membership),
    db: Session = Depends(get_db),
) -> ProductResponse:
    try:
        updates = product_data.model_dump(exclude_unset=True)
        product = _get_business_product(
            db,
            membership.business_id,
            product_id,
            lock=(
                "is_active" in updates
                and membership.role
                in {BusinessRole.OWNER.value, BusinessRole.ADMIN.value}
            ),
        )
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        if "is_active" in updates and membership.role not in {
            BusinessRole.OWNER.value,
            BusinessRole.ADMIN.value,
        }:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Your business role does not allow changing product status",
            )

        for field, value in updates.items():
            setattr(product, field, value)

        db.flush()
        db.refresh(product)
        product = _get_business_product(
            db,
            membership.business_id,
            product_id,
        )
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )
        response = _product_response(product)
        db.commit()
        return response
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to update product") from error


@router.delete(
    "/{product_id}",
    response_model=ProductResponse,
)
def delete_product(
    product_id: UUID,
    membership: BusinessMember = Depends(
        require_roles(BusinessRole.OWNER, BusinessRole.ADMIN)
    ),
    db: Session = Depends(get_db),
) -> ProductResponse:
    try:
        product = _get_business_product(
            db,
            membership.business_id,
            product_id,
            lock=True,
        )
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        product.is_active = False
        db.flush()
        db.refresh(product)
        product = _get_business_product(
            db,
            membership.business_id,
            product_id,
        )
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )
        response = _product_response(product)
        db.commit()
    except SQLAlchemyError as error:
        db.rollback()
        raise _database_error("Unable to archive product") from error

    return response
