from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import get_current_user, require_owner
from backend.models import StockAlert, User
from backend.schemas import StockAlertOut

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", response_model=list[StockAlertOut])
def list_alerts(
    resolved: bool = False,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        select(StockAlert)
        .where(
            StockAlert.business_id == user.business_id,
            StockAlert.is_resolved == resolved,
        )
        .order_by(StockAlert.created_at.desc(), StockAlert.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return db.scalars(query).all()


@router.patch("/{alert_id}/resolve", response_model=StockAlertOut)
def resolve_alert(
    alert_id: int,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    alert = db.scalar(
        select(StockAlert).where(
            StockAlert.id == alert_id,
            StockAlert.business_id == owner.business_id,
        )
    )
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")

    alert.is_resolved = True
    db.commit()
    db.refresh(alert)
    return alert