from datetime import date
from decimal import Decimal

from sqlalchemy import Date, Integer, Numeric
from sqlalchemy.orm import Mapped, mapped_column

from backend.database import Base


class DailyProductSales(Base):

    __tablename__ = "daily_product_sales"

    business_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sale_day: Mapped[date] = mapped_column(Date, primary_key=True)
    product_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    quantity_sold: Mapped[int] = mapped_column(Integer)
    revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    cost: Mapped[Decimal] = mapped_column(Numeric(14, 2))


class DailyTotals(Base):

    __tablename__ = "daily_totals"

    business_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sale_day: Mapped[date] = mapped_column(Date, primary_key=True)
    sales_count: Mapped[int] = mapped_column(Integer)
    items_sold: Mapped[int] = mapped_column(Integer)
    revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    cost: Mapped[Decimal] = mapped_column(Numeric(14, 2))


class DailyCategorySales(Base):
    """Daily totals per category. sales_count = sales that contain the category."""

    __tablename__ = "daily_category_sales"

    business_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sale_day: Mapped[date] = mapped_column(Date, primary_key=True)
    category_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sales_count: Mapped[int] = mapped_column(Integer)
    items_sold: Mapped[int] = mapped_column(Integer)
    revenue: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    cost: Mapped[Decimal] = mapped_column(Numeric(14, 2))