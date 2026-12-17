from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from backend.models import Category, Product
from backend.models_aggregates import (
    DailyCategorySales,
    DailyProductSales,
    DailyTotals,
)

MAX_DAILY_RANGE_DAYS = 366
MAX_MONTHLY_RANGE_DAYS = 3660


def _money(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _daily_table(category_id: int | None):
    """Daily totals of the whole business, or of one category.

    Both tables have the same columns (sale_day, sales_count, items_sold,
    revenue, cost). Everything is read from small tables kept up to date
    inside the sale transaction (see services/aggregates.py).
    """
    return DailyTotals if category_id is None else DailyCategorySales


def _per_product(
    business_id: int,
    date_from: date | None,
    date_to: date | None,
    category_id: int | None,
):
    """Totals per product (one row per product), read from the small
    daily_product_sales table instead of all sold rows."""
    query = (
        select(
            DailyProductSales.product_id.label("product_id"),
            func.sum(DailyProductSales.quantity_sold).label("quantity_sold"),
            func.sum(DailyProductSales.revenue).label("revenue"),
            func.sum(DailyProductSales.cost).label("cost"),
        )
        .where(DailyProductSales.business_id == business_id)
        .group_by(DailyProductSales.product_id)
    )

    if date_from is not None:
        query = query.where(DailyProductSales.sale_day >= date_from)

    if date_to is not None:
        query = query.where(DailyProductSales.sale_day <= date_to)

    if category_id is not None:
        category_products = select(Product.id).where(
            Product.business_id == business_id,
            Product.category_id == category_id,
        )
        query = query.where(
            DailyProductSales.product_id.in_(category_products)
        )

    return query.subquery()


def resolve_range(
    period: str, date_from: date | None, date_to: date | None
) -> tuple[date, date]:
    """Default range: last 30 days (daily) or last 12 months (monthly)."""
    date_to = date_to or date.today()

    if date_from is None:
        date_from = date_to - timedelta(
            days=29 if period == "day" else 364
        )

    if date_from > date_to:
        raise ValueError("date_from must not be after date_to")

    days = (date_to - date_from).days + 1

    if period == "day" and days > MAX_DAILY_RANGE_DAYS:
        raise ValueError(
            f"Daily range is limited to {MAX_DAILY_RANGE_DAYS} days. "
            "Use period=month for longer ranges"
        )

    if days > MAX_MONTHLY_RANGE_DAYS:
        raise ValueError("Range is too long (maximum 10 years)")

    return date_from, date_to


def _period_keys(period: str, date_from: date, date_to: date):
    """Every day (or month) in the range, so empty periods show as zero."""
    if period == "day":
        current = date_from
        while current <= date_to:
            yield current.isoformat()
            current += timedelta(days=1)
    else:
        year, month = date_from.year, date_from.month

        while (year, month) <= (date_to.year, date_to.month):
            yield f"{year}-{month:02d}"
            month += 1
            if month == 13:
                year, month = year + 1, 1


def get_summary(
    db: Session,
    business_id: int,
    date_from: date | None,
    date_to: date | None,
    category_id: int | None,
) -> dict:
    table = _daily_table(category_id)

    query = select(
        func.coalesce(func.sum(table.revenue), 0).label("revenue"),
        func.coalesce(func.sum(table.cost), 0).label("cost"),
        func.coalesce(func.sum(table.items_sold), 0).label("items_sold"),
        func.coalesce(func.sum(table.sales_count), 0).label("sales_count"),
    ).where(table.business_id == business_id)

    if category_id is not None:
        query = query.where(table.category_id == category_id)
    if date_from is not None:
        query = query.where(table.sale_day >= date_from)
    if date_to is not None:
        query = query.where(table.sale_day <= date_to)

    row = db.execute(query).one()

    revenue = _money(row.revenue)
    cost = _money(row.cost)
    sales_count = int(row.sales_count)
    average = revenue / sales_count if sales_count else Decimal("0")

    return {
        "sales_count": sales_count,
        "items_sold": int(row.items_sold),
        "revenue": revenue,
        "cost": cost,
        "profit": revenue - cost,
        "average_sale_value": _money(average),
    }


def get_revenue_series(
    db: Session,
    business_id: int,
    period: str,
    date_from: date,
    date_to: date,
    category_id: int | None,
) -> list[dict]:
    table = _daily_table(category_id)

    if period == "day":
        columns = [table.sale_day.label("period")]
        groups = [table.sale_day]
    else:
        year = func.year(table.sale_day)
        month = func.month(table.sale_day)
        columns = [year.label("year"), month.label("month")]
        groups = [year, month]

    query = (
        select(
            *columns,
            func.sum(table.revenue).label("revenue"),
            func.sum(table.cost).label("cost"),
            func.sum(table.sales_count).label("sales_count"),
        )
        .where(
            table.business_id == business_id,
            table.sale_day >= date_from,
            table.sale_day <= date_to,
        )
        .group_by(*groups)
        .order_by(*groups)
    )

    if category_id is not None:
        query = query.where(table.category_id == category_id)

    found = {}

    for row in db.execute(query).all():
        if period == "day":
            key = str(row.period)
        else:
            key = f"{row.year}-{int(row.month):02d}"

        found[key] = row

    points = []

    for key in _period_keys(period, date_from, date_to):
        row = found.get(key)

        revenue = _money(row.revenue) if row else Decimal("0.00")
        cost = _money(row.cost) if row else Decimal("0.00")

        points.append(
            {
                "period": key,
                "revenue": revenue,
                "cost": cost,
                "profit": revenue - cost,
                "sales_count": int(row.sales_count) if row else 0,
            }
        )

    return points


def get_top_products(
    db: Session,
    business_id: int,
    metric: str,
    limit: int,
    date_from: date | None,
    date_to: date | None,
    category_id: int | None,
) -> list[dict]:
    totals = _per_product(business_id, date_from, date_to, category_id)
    profit = totals.c.revenue - totals.c.cost

    order_column = {
        "quantity": totals.c.quantity_sold,
        "revenue": totals.c.revenue,
        "profit": profit,
    }[metric]

    query = (
        select(
            Product.id.label("product_id"),
            Product.name.label("name"),
            totals.c.quantity_sold,
            totals.c.revenue,
            profit.label("profit"),
        )
        .select_from(Product)
        .join(totals, totals.c.product_id == Product.id)
        .where(Product.business_id == business_id)
        .order_by(order_column.desc(), Product.name)
        .limit(limit)
    )

    return [
        {
            "product_id": row.product_id,
            "name": row.name,
            "quantity_sold": int(row.quantity_sold),
            "revenue": _money(row.revenue),
            "profit": _money(row.profit),
        }
        for row in db.execute(query).all()
    ]


def get_by_category(
    db: Session,
    business_id: int,
    date_from: date | None,
    date_to: date | None,
) -> list[dict]:
    totals = _per_product(business_id, date_from, date_to, None)

    revenue = func.sum(totals.c.revenue).label("revenue")
    profit = func.sum(totals.c.revenue - totals.c.cost).label("profit")
    quantity = func.sum(totals.c.quantity_sold).label("quantity_sold")

    query = (
        select(
            Product.category_id.label("category_id"),
            Category.name.label("category_name"),
            revenue,
            profit,
            quantity,
        )
        .select_from(totals)
        .join(Product, Product.id == totals.c.product_id)
        .outerjoin(
            Category,
            and_(
                Category.id == Product.category_id,
                Category.business_id == Product.business_id,
            ),
        )
        .where(Product.business_id == business_id)
        .group_by(Product.category_id, Category.name)
        .order_by(revenue.desc())
    )

    return [
        {
            "category_id": row.category_id,
            "category_name": row.category_name or "Uncategorized",
            "revenue": _money(row.revenue),
            "profit": _money(row.profit),
            "quantity_sold": int(row.quantity_sold),
        }
        for row in db.execute(query).all()
    ]