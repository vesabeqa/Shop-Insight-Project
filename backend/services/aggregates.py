"""Daily aggregate tables (daily_totals, daily_product_sales,
daily_category_sales).

They are DERIVED data: sales and sale_items stay the source of truth.
- add_sale_to_aggregates: called inside the sale transaction, so the totals
are always in step with the sales.
- rebuild_aggregates: recalculates everything from sales/sale_items.
- rebuild_category_aggregates: only the category table (used when a product
changes category).
- check_aggregates: compares the aggregates with the raw data.
"""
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

UPSERT_CATEGORY_DAY = text(
    """
    INSERT INTO daily_category_sales
    (business_id, sale_day, category_id, sales_count, items_sold, revenue, cost)
    VALUES
    (:business_id, :sale_day, :category_id, 1, :items_sold, :revenue, :cost)
    AS new_row
    ON DUPLICATE KEY UPDATE
    sales_count = daily_category_sales.sales_count + 1,
    items_sold = daily_category_sales.items_sold + new_row.items_sold,
    revenue = daily_category_sales.revenue + new_row.revenue,
    cost = daily_category_sales.cost + new_row.cost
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

CATEGORY_REBUILD_STATEMENTS = [
    text("DELETE FROM daily_category_sales WHERE business_id = :b"),
    text(
        """
        INSERT INTO daily_category_sales
        (business_id, sale_day, category_id, sales_count, items_sold,
        revenue, cost)
        SELECT s.business_id, DATE(s.sale_date), p.category_id,
        COUNT(DISTINCT s.id),
        SUM(si.quantity),
        SUM(si.quantity * si.unit_price),
        SUM(si.quantity * si.unit_cost)
        FROM sales s
        JOIN sale_items si
        ON si.sale_id = s.id AND si.business_id = s.business_id
        JOIN products p
        ON p.id = si.product_id AND p.business_id = si.business_id
        WHERE s.business_id = :b AND p.category_id IS NOT NULL
        GROUP BY s.business_id, DATE(s.sale_date), p.category_id
        """
    ),
]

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
] + CATEGORY_REBUILD_STATEMENTS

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

RAW_CATEGORY_DAILY = text(
    """
    SELECT DATE(s.sale_date) AS sale_day, p.category_id AS category_id,
    COUNT(DISTINCT s.id) AS sales_count,
    SUM(si.quantity) AS items_sold,
    SUM(si.quantity * si.unit_price) AS revenue,
    SUM(si.quantity * si.unit_cost) AS cost
    FROM sales s
    JOIN sale_items si
    ON si.sale_id = s.id AND si.business_id = s.business_id
    JOIN products p
    ON p.id = si.product_id AND p.business_id = si.business_id
    WHERE s.business_id = :b AND p.category_id IS NOT NULL
    GROUP BY DATE(s.sale_date), p.category_id
    """
)

AGG_CATEGORY_DAILY = text(
    """
    SELECT sale_day, category_id, sales_count, items_sold, revenue, cost
    FROM daily_category_sales WHERE business_id = :b
    """
)


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def add_sale_to_aggregates(db: Session, sale: Sale, lines: list[tuple]) -> None:
    """Add one sale to the daily totals. Does not commit.

    lines: (product_id, quantity, unit_price, unit_cost, category_id) for
    every item of the sale (category_id may be None).
    Call it after db.flush() and before db.commit(), in the sale transaction.
    """
    sale_day = sale.sale_date.date()
    # Same order in every sale = no deadlocks between parallel sales
    ordered = sorted(lines, key=lambda line: line[0])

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
            for product_id, quantity, unit_price, unit_cost, _category in ordered
        ],
    )

    per_category: dict[int, dict] = {}
    for _product, quantity, unit_price, unit_cost, category_id in ordered:
        if category_id is None:
            continue
        entry = per_category.setdefault(
            category_id,
            {"items": 0, "revenue": Decimal("0"), "cost": Decimal("0")},
        )
        entry["items"] += quantity
        entry["revenue"] += unit_price * quantity
        entry["cost"] += unit_cost * quantity

    if per_category:
        db.execute(
            UPSERT_CATEGORY_DAY,
            [
                {
                    "business_id": sale.business_id,
                    "sale_day": sale_day,
                    "category_id": category_id,
                    "items_sold": entry["items"],
                    "revenue": entry["revenue"],
                    "cost": entry["cost"],
                }
                for category_id, entry in sorted(per_category.items())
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
    """Recalculate all daily totals of one business from sales and sale_items."""
    for statement in REBUILD_STATEMENTS:
        db.execute(statement, {"b": business_id})
    db.commit()


def rebuild_category_aggregates(db: Session, business_id: int) -> None:
    """Recalculate only the category totals (after a product changes category)."""
    for statement in CATEGORY_REBUILD_STATEMENTS:
        db.execute(statement, {"b": business_id})
    db.commit()


def check_aggregates(db: Session, business_id: int) -> dict:
    """Compare the aggregate tables with the raw data."""

    def day_rows(statement) -> dict:
        return {
            row.sale_day: (
                int(row.sales_count),
                int(row.items_sold),
                _money(row.revenue),
                _money(row.cost),
            )
            for row in db.execute(statement, {"b": business_id}).all()
        }

    def product_rows(statement) -> dict:
        return {
            (row.sale_day, row.product_id): (
                int(row.quantity_sold),
                _money(row.revenue),
                _money(row.cost),
            )
            for row in db.execute(statement, {"b": business_id}).all()
        }

    def category_rows(statement) -> dict:
        return {
            (row.sale_day, row.category_id): (
                int(row.sales_count),
                int(row.items_sold),
                _money(row.revenue),
                _money(row.cost),
            )
            for row in db.execute(statement, {"b": business_id}).all()
        }

    def mismatches(raw: dict, agg: dict) -> int:
        return sum(
            1 for key in raw.keys() | agg.keys() if raw.get(key) != agg.get(key)
        )

    raw_days, agg_days = day_rows(RAW_DAILY), day_rows(AGG_DAILY)
    raw_products = product_rows(RAW_PRODUCT_DAILY)
    agg_products = product_rows(AGG_PRODUCT_DAILY)
    raw_categories = category_rows(RAW_CATEGORY_DAILY)
    agg_categories = category_rows(AGG_CATEGORY_DAILY)

    return {
        "days_checked": len(raw_days | agg_days),
        "day_mismatches": mismatches(raw_days, agg_days),
        "product_days_checked": len(raw_products | agg_products),
        "product_day_mismatches": mismatches(raw_products, agg_products),
        "category_days_checked": len(raw_categories | agg_categories),
        "category_day_mismatches": mismatches(raw_categories, agg_categories),
    }