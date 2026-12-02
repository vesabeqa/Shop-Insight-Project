from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import require_owner
from backend.models import Category, User
from backend.schemas import (
    AnalyticsSummary,
    CategoryRevenue,
    RevenuePoint,
    TopProduct,
)
from backend.services import analytics


# Only the owner sees revenue and profit
router = APIRouter(prefix="/analytics", tags=["analytics"])


def _check_order(date_from: date | None, date_to: date | None) -> None:
    if date_from and date_to and date_from > date_to:
        raise HTTPException(
            status_code=422,
            detail="date_from must not be after date_to",
        )


def _check_category(
    db: Session, business_id: int, category_id: int | None
):
    if category_id is None:
        return

    found = db.scalar(
        select(Category.id).where(
            Category.id == category_id,
            Category.business_id == business_id,
        )
    )

    if found is None:
        raise HTTPException(
            status_code=404,
            detail="Category not found",
        )


@router.get("/summary", response_model=AnalyticsSummary)
def summary(
    date_from: date | None = None,
    date_to: date | None = None,
    category_id: int | None = None,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    _check_order(date_from, date_to)
    _check_category(db, owner.business_id, category_id)

    data = analytics.get_summary(
        db, owner.business_id, date_from, date_to, category_id
    )

    return AnalyticsSummary(
        date_from=date_from,
        date_to=date_to,
        **data,
    )


@router.get("/revenue", response_model=list[RevenuePoint])
def revenue(
    period: Literal["day", "month"] = "day",
    date_from: date | None = None,
    date_to: date | None = None,
    category_id: int | None = None,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    try:
        date_from, date_to = analytics.resolve_range(
            period, date_from, date_to
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        )

    _check_category(db, owner.business_id, category_id)

    return analytics.get_revenue_series(
        db,
        owner.business_id,
        period,
        date_from,
        date_to,
        category_id,
    )


@router.get("/top-products", response_model=list[TopProduct])
def top_products(
    metric: Literal["quantity", "revenue", "profit"] = "revenue",
    limit: int = Query(default=5, ge=1, le=50),
    date_from: date | None = None,
    date_to: date | None = None,
    category_id: int | None = None,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    _check_order(date_from, date_to)
    _check_category(db, owner.business_id, category_id)

    return analytics.get_top_products(
        db,
        owner.business_id,
        metric,
        limit,
        date_from,
        date_to,
        category_id,
    )


@router.get("/by-category", response_model=list[CategoryRevenue])
def by_category(
    date_from: date | None = None,
    date_to: date | None = None,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    _check_order(date_from, date_to)

    return analytics.get_by_category(
        db,
        owner.business_id,
        date_from,
        date_to,
    )
