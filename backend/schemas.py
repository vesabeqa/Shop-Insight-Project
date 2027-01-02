from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator


class CreateUserRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    full_name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        # bcrypt accepts a maximum of 72 bytes
        if len(value.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes long")
        return value


class RegisterRequest(CreateUserRequest):
    business_name: str = Field(min_length=2, max_length=150)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    full_name: str
    email: EmailStr
    role: str
    created_at: datetime | None = None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut



class ProductCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    category_id: int | None = None
    purchase_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    selling_price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    stock_quantity: int = Field(default=0, ge=0, le=1_000_000)
    low_stock_threshold: int = Field(default=5, ge=0, le=1_000_000)


class ProductUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    category_id: int | None = None

    purchase_price: Decimal | None = Field(
        default=None, ge=0, max_digits=10, decimal_places=2
    )
    selling_price: Decimal | None = Field(
        default=None, ge=0, max_digits=10, decimal_places=2
    )
    stock_quantity: int | None = Field(
        default=None, ge=0, le=1_000_000
    )
    low_stock_threshold: int | None = Field(
        default=None, ge=0, le=1_000_000
    )

    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_update(self):
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")

        for field in (
            "name",
            "purchase_price",
            "selling_price",
            "stock_quantity",
            "low_stock_threshold",
            "is_active",
        ):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")

        return self


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    category_id: int | None
    name: str
    description: str | None
    purchase_price: Decimal
    selling_price: Decimal
    stock_quantity: int
    low_stock_threshold: int
    is_active: bool
    created_at: datetime
    updated_at: datetime | None = None

    
class CategoryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)


class CategoryUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(
        default=None,
        min_length=1,
        max_length=100,
    )


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    name: str

class SaleItemCreate(BaseModel):
    product_id: int = Field(gt=0)
    quantity: int = Field(gt=0, le=10_000)


class SaleCreate(BaseModel):
    items: list[SaleItemCreate] = Field(min_length=1, max_length=100)


class SaleItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    product_id: int
    quantity: int
    unit_price: Decimal
    unit_cost: Decimal


class SaleSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    total_amount: Decimal
    sale_date: datetime


class SaleOut(BaseModel):
    id: int
    business_id: int
    user_id: int
    total_amount: Decimal
    sale_date: datetime
    items: list[SaleItemOut]


class StockAlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    business_id: int
    product_id: int
    message: str
    is_resolved: bool
    created_at: datetime | None = None


class AnalyticsSummary(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    sales_count: int
    items_sold: int
    revenue: Decimal
    cost: Decimal
    profit: Decimal
    average_sale_value: Decimal


class RevenuePoint(BaseModel):
    period: str
    revenue: Decimal
    cost: Decimal
    profit: Decimal
    sales_count: int


class TopProduct(BaseModel):
    product_id: int
    name: str
    quantity_sold: int
    revenue: Decimal
    profit: Decimal


class CategoryRevenue(BaseModel):
    category_id: int | None
    category_name: str
    revenue: Decimal
    profit: Decimal
    quantity_sold: int

class ForecastPoint(BaseModel):
    day: date
    revenue: Decimal


class ForecastMetrics(BaseModel):
    mae: Decimal
    mape_percent: float
    baseline_mae: Decimal
    improvement_percent: float
    test_days: int


class ForecastOut(BaseModel):
    algorithm: str
    trained_on_days: int
    history_end: date
    metrics: ForecastMetrics
    forecast_total: Decimal
    forecast: list[ForecastPoint]


class MonthlyReportRow(BaseModel):
    report_month: str
    category_id: int | None
    category_name: str
    sales_count: int
    items_sold: int
    revenue: Decimal
    cost: Decimal
    profit: Decimal
    revenue_share_pct: Decimal
    revenue_growth_pct: Decimal | None
    category_rank: int
    generated_at: datetime

class ImportErrorOut(BaseModel):
    line: int
    message: str


class ImportResult(BaseModel):
    import_id: int
    file_name: str
    total_rows: int
    sales_imported: int
    rows_imported: int
    rows_rejected: int
    errors: list[ImportErrorOut]
    errors_truncated: bool


class ImportSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    file_name: str
    total_rows: int
    successful_rows: int
    rejected_rows: int
    imported_at: datetime | None = None


class ImportDetail(ImportSummary):
    error_details: str | None = None