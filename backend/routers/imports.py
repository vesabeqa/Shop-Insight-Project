from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.dependencies import require_owner
from backend.models import ImportLog, User
from backend.schemas import ImportDetail, ImportResult, ImportSummary
from backend.services.csv_import import MAX_BYTES, ImportFileError, import_sales_csv

router = APIRouter(prefix="/imports", tags=["imports"])


@router.post("/sales", response_model=ImportResult)
def import_sales(
    file: UploadFile = File(...),
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    
    content = file.file.read(MAX_BYTES + 1)
    try:
        return import_sales_csv(db, owner, file.filename or "upload.csv", content)
    except ImportFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


@router.get("", response_model=list[ImportSummary])
def list_imports(
    limit: int = Query(default=20, ge=1, le=100),
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(ImportLog)
        .where(ImportLog.business_id == owner.business_id)
        .order_by(ImportLog.id.desc())
        .limit(limit)
    ).all()


@router.get("/{import_id}", response_model=ImportDetail)
def get_import(
    import_id: int,
    owner: User = Depends(require_owner),
    db: Session = Depends(get_db),
):
    log = db.scalar(
        select(ImportLog).where(
            ImportLog.id == import_id,
            ImportLog.business_id == owner.business_id,
        )
    )
    if log is None:
        raise HTTPException(status_code=404, detail="Import not found")
    return log