from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import require_owner
from backend.models import Category, User
from backend.schemas import ForecastOut
from backend.services.forecast import MAX_HORIZON, NotEnoughData, build_forecast

router = APIRouter(prefix="/analytics", tags=["forecast"])


@router.get("/forecast", response_model=ForecastOut)
def forecast(
    days: int = Query(default=30, ge=7, le=MAX_HORIZON),
    category_id: int | None = None,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    """Owner-only: forecast of the daily revenue for the next days."""
    if category_id is not None:
        found = db.scalar(
            select(Category.id).where(
                Category.id == category_id,
                Category.business_id == owner.business_id,
            )
        )
        if found is None:
            raise HTTPException(status_code=404, detail="Category not found")

    try:
        return build_forecast(db, owner.business_id, days, category_id)
    except NotEnoughData as exc:
        raise HTTPException(status_code=422, detail=str(exc))