from datetime import date, datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user
from backend.models import Sale, SaleItem, User
from backend.schemas import SaleCreate, SaleItemOut, SaleOut, SaleSummaryOut
from backend.services.sales import SaleError, create_sale

router = APIRouter(prefix="/sales", tags=["sales"])


def _to_out(db: Session, sale: Sale) -> SaleOut:
    items = db.scalars(
        select(SaleItem).where(SaleItem.sale_id == sale.id).order_by(SaleItem.id)
    ).all()
    return SaleOut(
        id=sale.id,
        business_id=sale.business_id,
        user_id=sale.user_id,
        total_amount=sale.total_amount,
        sale_date=sale.sale_date,
        items=[SaleItemOut.model_validate(item) for item in items],
    )


@router.post("", response_model=SaleOut, status_code=status.HTTP_201_CREATED)
def record_sale(
    data: SaleCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        sale = create_sale(db, user, data)
    except SaleError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)
    return _to_out(db, sale)


@router.get("", response_model=list[SaleSummaryOut])
def list_sales(
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="date_from must not be after date_to")

    query = select(Sale).where(Sale.business_id == user.business_id)
    if user.role != "owner":  
        query = query.where(Sale.user_id == user.id)
    if date_from:
        query = query.where(Sale.sale_date >= datetime.combine(date_from, time.min))
    if date_to:
        query = query.where(
            Sale.sale_date < datetime.combine(date_to + timedelta(days=1), time.min)
        )

    query = query.order_by(Sale.sale_date.desc(), Sale.id.desc())
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.get("/{sale_id}", response_model=SaleOut)
def get_sale(
    sale_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Sale).where(
        Sale.id == sale_id,
        Sale.business_id == user.business_id,
    )
    if user.role != "owner":
        query = query.where(Sale.user_id == user.id)

    sale = db.scalar(query)
    if sale is None:
        raise HTTPException(status_code=404, detail="Sale not found")
    return _to_out(db, sale)