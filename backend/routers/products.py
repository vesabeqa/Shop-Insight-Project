
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user, require_owner
from backend.models import Category, Product, User
from backend.schemas import ProductCreate, ProductUpdate, ProductOut
from backend.services.stock import sync_stock_alert
from backend.services.aggregates import rebuild_category_aggregates


router = APIRouter(prefix="/products", tags=["products"])


def get_product_or_404(
    db: Session, user: User, product_id: int
) -> Product:
    product = db.scalar(
        select(Product).where(
            Product.id == product_id,
            Product.business_id == user.business_id,
        )
    )

    if product is None or (
        not product.is_active and user.role != "owner"
    ):
        raise HTTPException(
            status_code=404,
            detail="Product not found",
        )

    return product


def check_category(db: Session, business_id: int, category_id: int | None):
    if category_id is None:
        return

    category = db.scalar(
        select(Category.id).where(
            Category.id == category_id,
            Category.business_id == business_id,
        )
    )

    if category is None:
        raise HTTPException(
           status_code=422,
           detail="Category does not exist in your business",
        )


@router.post(
    "",
    response_model=ProductOut,
    status_code=status.HTTP_201_CREATED,
)
def create_product(
    data: ProductCreate,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    check_category(db, owner.business_id, data.category_id)

    product = Product(
        business_id=owner.business_id,
        **data.model_dump(),
    )

    db.add(product)

    try:
        db.flush()
        sync_stock_alert(db, product)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Could not create product",
        )

    db.refresh(product)
    return product


@router.get("", response_model=list[ProductOut])
def list_products(
    search: str | None = Query(default=None, max_length=100),
    category_id: int | None = None,
    include_inactive: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if include_inactive and current_user.role != "owner":
        raise HTTPException(
            status_code=403,
            detail="Only the owner can see deactivated products",
        )

    query = select(Product).where(
        Product.business_id == current_user.business_id
    )

    if not include_inactive:
        query = query.where(Product.is_active.is_(True))

    if search:
        query = query.where(
            Product.name.contains(search, autoescape=True)
        )

    if category_id is not None:
        query = query.where(Product.category_id == category_id)

    query = query.order_by(Product.name, Product.id).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.get("/low-stock", response_model=list[ProductOut])
def low_stock_products(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        select(Product)
        .where(
            Product.business_id == current_user.business_id,
            Product.is_active.is_(True),
            Product.stock_quantity <= Product.low_stock_threshold,
        )
        .order_by(Product.stock_quantity, Product.name)
    )

    return db.scalars(query).all()



@router.get("/{product_id}", response_model=ProductOut)
def get_product(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return get_product_or_404(
        db, current_user, product_id
    )


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    data: ProductUpdate,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    product = get_product_or_404(
        db, owner, product_id
    )

    updates = data.model_dump(exclude_unset=True)

    category_changed = (
    "category_id" in updates
    and updates["category_id"] != product.category_id
)

    if "category_id" in updates:
        check_category(
            db, owner.business_id, updates["category_id"]
        )

    for field, value in updates.items():
        setattr(product, field, value)
        sync_stock_alert(db, product)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Could not update product",
        )

    db.refresh(product)

    if category_changed:
        # category totals follow the product's current category
        rebuild_category_aggregates(db, owner.business_id)

    return product


@router.delete("/{product_id}")
def delete_product(
    product_id: int,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    product = get_product_or_404(
        db, owner, product_id
    )

    product.is_active = False
    db.commit()

    return {"message": "Product deactivated successfully"}
