
from sqlalchemy import text
from sqlalchemy.orm import Session

MONTHLY_REPORT = text(
    """
    SELECT report_month, category_id, category_name, sales_count, items_sold,
           revenue, cost, profit, revenue_share_pct, revenue_growth_pct,
           category_rank, generated_at
    FROM monthly_category_report
    WHERE business_id = :business_id
    ORDER BY report_month, category_rank
    """
)


def get_monthly_report(db: Session, business_id: int) -> list[dict]:
    """The monthly report that the Spark batch job saved for this business."""
    rows = db.execute(MONTHLY_REPORT, {"business_id": business_id}).mappings().all()
    return [dict(row) for row in rows]
