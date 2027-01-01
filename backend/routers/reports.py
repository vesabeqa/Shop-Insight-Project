
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import require_owner
from backend.models import User
from backend.schemas import MonthlyReportRow
from backend.services.reports import get_monthly_report

router = APIRouter(prefix="/analytics", tags=["reports"])


@router.get("/monthly-report", response_model=list[MonthlyReportRow])
def monthly_report(
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    """Owner-only: monthly report by category, made by the Spark batch job."""
    return get_monthly_report(db, owner.business_id)
