from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.models import Sale

UPSERT_PRODUCT_DAY = text(
    """
    INSERT INTO daily_product_sales
        (business_id, sale_day, product_id, quantity_sold, revenue, cost)
    VALUES
        (:business_id, :sale_day, :product_id, :quantity_sold, :revenue, :cost)
        AS new_row
    ON DUPLICATE KEY UPDATE
        quantity_sold = daily_product_sales.quantity_sold + new_row.quantity_sold,
        revenue = daily_product_sales.revenue + new_row.revenue,
        cost = daily_product_sales.cost + new_row.cost
    """
)

UPSERT_TOTALS = text(
    """
    INSERT INTO daily_totals
        (business_id, sale_day, sales_count, items_sold, revenue, cost)
    VALUES
        (:business_id, :sale_day, 1, :items_sold, :revenue, :cost)
        AS new_row
    ON DUPLICATE KEY UPDATE
        sales_count = daily_totals.sales_count + 1,
        items_sold = daily_totals.items_sold + new_row.items_sold,
        revenue = daily_totals.revenue + new_row.revenue,
        cost = daily_totals.cost + new_row.cost
    """
)

REBUILD_STATEMENTS = [
    text("DELETE FROM daily_product_sales WHERE business_id = :b"),
    text(
        """
        INSERT INTO daily_product_sales
            (business_id, sale_day, product_id, quantity_sold, revenue, cost)
        SELECT s.business_id, DATE(s.sale_date), si.product_id,
               SUM(si.quantity),
               SUM(si.quantity * si.unit_price),
               SUM(si.quantity * si.unit_cost)
        FROM sales s
        JOIN sale_items si
          ON si.sale_id = s.id AND si.business_id = s.business_id
        WHERE s.business_id = :b
        GROUP BY s.business_id, DATE(s.sale_date), si.product_id
        """
    ),
    text("DELETE FROM daily_totals WHERE business_id = :b"),
    text(
        """
        INSERT INTO daily_totals
            (business_id, sale_day, sales_count, items_sold, revenue, cost)
        SELECT s.business_id, DATE(s.sale_date),
               COUNT(DISTINCT s.id),
               SUM(si.quantity),
               SUM(si.quantity * si.unit_price),
               SUM(si.quantity * si.unit_cost)
        FROM sales s
        JOIN sale_items si
          ON si.sale_id = s.id AND si.business_id = s.business_id
        WHERE s.business_id = :b
        GROUP BY s.business_id, DATE(s.sale_date)
        """
    ),
]

RAW_DAILY = text(
    """
    SELECT DATE(s.sale_date) AS sale_day,
           COUNT(DISTINCT s.id) AS sales_count,
           SUM(si.quantity) AS items_sold,
           SUM(si.quantity * si.unit_price) AS revenue,
           SUM(si.quantity * si.unit_cost) AS cost
    FROM sales s
    JOIN sale_items si
      ON si.sale_id = s.id AND si.business_id = s.business_id
    WHERE s.business_id = :b
    GROUP BY DATE(s.sale_date)
    """
)

AGG_DAILY = text(
    """
    SELECT sale_day, sales_count, items_sold, revenue, cost
    FROM daily_totals WHERE business_id = :b
    """
)

RAW_PRODUCT_DAILY = text(
    """
    SELECT DATE(s.sale_date) AS sale_day, si.product_id AS product_id,
           SUM(si.quantity) AS quantity_sold,
           SUM(si.quantity * si.unit_price) AS revenue,
           SUM(si.quantity * si.unit_cost) AS cost
    FROM sales s
    JOIN sale_items si
      ON si.sale_id = s.id AND si.business_id = s.business_id
    WHERE s.business_id = :b
    GROUP BY DATE(s.sale_date), si.product_id
    """
)

AGG_PRODUCT_DAILY = text(
    """
    SELECT sale_day, product_id, quantity_sold, revenue, cost
    FROM daily_product_sales WHERE business_id = :b
    """
)


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def add_sale_to_aggregates(db: Session, sale: Sale, lines: list[tuple]) -> None:
    sale_day = sale.sale_date.date()
    ordered = sorted(lines, key=lambda line: line[0])  # same order = no deadlocks

    db.execute(
        UPSERT_PRODUCT_DAY,
        [
            {
                "business_id": sale.business_id,
                "sale_day": sale_day,
                "product_id": product_id,
                "quantity_sold": quantity,
                "revenue": unit_price * quantity,
                "cost": unit_cost * quantity,
            }
            for product_id, quantity, unit_price, unit_cost in ordered
        ],
    )

    db.execute(
        UPSERT_TOTALS,
        {
            "business_id": sale.business_id,
            "sale_day": sale_day,
            "items_sold": sum(line[1] for line in ordered),
            "revenue": sum(line[2] * line[1] for line in ordered),
            "cost": sum(line[3] * line[1] for line in ordered),
        },
    )


def rebuild_aggregates(db: Session, business_id: int) -> None:
    for statement in REBUILD_STATEMENTS:
        db.execute(statement, {"b": business_id})
    db.commit()


def check_aggregates(db: Session, business_id: int) -> dict:
    """Compare the aggregate tables with the raw data."""
    raw_days = {
        row.sale_day: (
            int(row.sales_count),
            int(row.items_sold),
            _money(row.revenue),
            _money(row.cost),
        )
        for row in db.execute(RAW_DAILY, {"b": business_id}).all()
    }
    agg_days = {
        row.sale_day: (
            int(row.sales_count),
            int(row.items_sold),
            _money(row.revenue),
            _money(row.cost),
        )
        for row in db.execute(AGG_DAILY, {"b": business_id}).all()
    }

    raw_products = {
        (row.sale_day, row.product_id): (
            int(row.quantity_sold),
            _money(row.revenue),
            _money(row.cost),
        )
        for row in db.execute(RAW_PRODUCT_DAILY, {"b": business_id}).all()
    }
    agg_products = {
        (row.sale_day, row.product_id): (
            int(row.quantity_sold),
            _money(row.revenue),
            _money(row.cost),
        )
        for row in db.execute(AGG_PRODUCT_DAILY, {"b": business_id}).all()
    }

    def mismatches(raw: dict, agg: dict) -> int:
        return sum(1 for key in raw.keys() | agg.keys() if raw.get(key) != agg.get(key))

    return {
        "days_checked": len(raw_days | agg_days),
        "day_mismatches": mismatches(raw_days, agg_days),
        "product_days_checked": len(raw_products | agg_products),
        "product_day_mismatches": mismatches(raw_products, agg_products),
    }