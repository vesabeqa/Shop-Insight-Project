import csv
import io
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.models import ImportLog, ProcessedEvent, Product, Sale, SaleItem, User
from backend.services.aggregates import add_sale_to_aggregates

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
MAX_REF_LENGTH = 60
MAX_QUANTITY = 10_000
MAX_PRICE = Decimal("99999999.99")
MIN_DATE = datetime(2000, 1, 1)
MAX_ERRORS_SHOWN = 100
MAX_ERROR_TEXT = 60_000
REQUIRED_COLUMNS = ("sale_ref", "sale_date", "product", "quantity")


class ImportFileError(Exception):
    """The whole file cannot be used (wrong format, too big, empty...)."""


@dataclass
class Row:
    line: int
    sale_ref: str
    sale_date: datetime | None = None
    product: object | None = None
    quantity: int = 0
    price: Decimal | None = None
    error: str | None = None


@dataclass
class Validation:
    total_rows: int
    groups: dict  # sale_ref -> list[Row], only the sales that can be imported
    errors: dict  # line -> reason, for every rejected row


def _short(text: str, size: int = 60) -> str:
    return text if len(text) <= size else text[: size - 3] + "..."


def _decode(content: bytes) -> str:
    if len(content) > MAX_BYTES:
        raise ImportFileError(
            f"The file is too large (maximum {MAX_BYTES // (1024 * 1024)} MB)."
        )
    if not content.strip():
        raise ImportFileError("The file is empty.")
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ImportFileError("The file must be UTF-8 text (save it as CSV UTF-8).")


def _delimiter(first_line: str) -> str:
    counts = {d: first_line.count(d) for d in (",", ";", "\t")}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","


def _parse_date(text: str, now: datetime) -> datetime:
    text = text.strip()
    if not text:
        raise ValueError("sale_date is required")
    try:
        value = datetime.fromisoformat(text.replace("/", "-"))
    except ValueError:
        raise ValueError("sale_date must look like 2026-12-31 or 2026-12-31 14:30")
    if value.tzinfo is not None:
        value = value.astimezone(timezone.utc).replace(tzinfo=None)
    if len(text) <= 10:
        value = value.replace(hour=12)  # only a date: use noon
    if value < MIN_DATE:
        raise ValueError("sale_date is too old (before 2000)")
    if value > now:
        raise ValueError("sale_date is in the future")
    return value


def _parse_row(line, raw, delimiter, index, now) -> Row:
    sale_ref = (raw.get("sale_ref") or "").strip()
    row = Row(line=line, sale_ref=sale_ref)

    if not sale_ref:
        row.error = "sale_ref is required"
        return row
    if len(sale_ref) > MAX_REF_LENGTH:
        row.error = f"sale_ref is longer than {MAX_REF_LENGTH} characters"
        return row

    try:
        row.sale_date = _parse_date(raw.get("sale_date") or "", now)
    except ValueError as exc:
        row.error = str(exc)
        return row

    name = (raw.get("product") or "").strip()
    if not name:
        row.error = "product is required"
        return row
    matches = index.get(name.lower(), [])
    if not matches:
        row.error = f"unknown product '{_short(name)}'"
        return row
    if len(matches) > 1:
        row.error = f"several products are called '{_short(name)}'"
        return row
    row.product = matches[0]

    try:
        row.quantity = int((raw.get("quantity") or "").strip())
    except ValueError:
        row.error = "quantity must be a whole number"
        return row
    if not 1 <= row.quantity <= MAX_QUANTITY:
        row.error = f"quantity must be between 1 and {MAX_QUANTITY}"
        return row

    price_text = (raw.get("unit_price") or "").strip()
    if price_text:
        if delimiter != ",":
            price_text = price_text.replace(",", ".")  # decimal comma
        try:
            price = Decimal(price_text)
        except InvalidOperation:
            row.error = "unit_price is not a number"
            return row
        if not price.is_finite() or price < 0 or price > MAX_PRICE:
            row.error = "unit_price must be between 0 and 99999999.99"
            return row
        if price != price.quantize(Decimal("0.01")):
            row.error = "unit_price can have at most 2 decimals"
            return row
        row.price = price

    return row


def validate_csv(content, products, already_imported, now=None) -> Validation:
    """Check the file. No database access here, except the callback."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    text = _decode(content)

    first_line = text.splitlines()[0] if text.splitlines() else ""
    delimiter = _delimiter(first_line)
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    headers = [(name or "").strip().lower() for name in (reader.fieldnames or [])]
    reader.fieldnames = headers

    missing = [column for column in REQUIRED_COLUMNS if column not in headers]
    if missing:
        raise ImportFileError(
            "Missing columns: " + ", ".join(missing)
            + ". Required: sale_ref, sale_date, product, quantity "
            "(unit_price is optional)."
        )

    index: dict[str, list] = {}
    for product in products:
        index.setdefault(product.name.strip().lower(), []).append(product)

    rows: list[Row] = []
    for raw in reader:
        if not any((value or "").strip() for value in raw.values() if value is not None):
            continue  # empty line
        if len(rows) >= MAX_ROWS:
            raise ImportFileError(f"Too many rows (maximum {MAX_ROWS}).")
        rows.append(_parse_row(reader.line_num, raw, delimiter, index, now))

    if not rows:
        raise ImportFileError("The file has no data rows.")

    groups: dict[str, list[Row]] = {}
    for row in rows:
        if row.sale_ref:
            groups.setdefault(row.sale_ref, []).append(row)

    imported = already_imported(list(groups))

    for ref, members in groups.items():
        valid = [row for row in members if not row.error]

        if ref in imported:
            for row in valid:
                row.error = f"sale '{_short(ref)}' was already imported"
        else:
            first = valid[0] if valid else None
            seen_products = set()
            for row in valid:
                if row.sale_date != first.sale_date:
                    row.error = "a different date than the first line of this sale"
                elif row.product.id in seen_products:
                    row.error = f"product appears twice in sale '{_short(ref)}'"
                else:
                    seen_products.add(row.product.id)

        first_problem = next((row for row in members if row.error), None)
        if first_problem:
            for row in members:
                if not row.error:
                    row.error = (
                        f"skipped: sale '{_short(ref)}' has a problem "
                        f"on line {first_problem.line}"
                    )

    ok_groups = {
        ref: members
        for ref, members in groups.items()
        if not any(row.error for row in members)
    }
    errors = {row.line: row.error for row in rows if row.error}

    return Validation(total_rows=len(rows), groups=ok_groups, errors=errors)


def import_sales_csv(db: Session, owner: User, file_name: str, content: bytes) -> dict:
    business_id = owner.business_id

    products = db.scalars(
        select(Product).where(Product.business_id == business_id)
    ).all()

    def already_imported(refs: list[str]) -> set[str]:
        keys = {f"csv:{business_id}:{ref}": ref for ref in refs}
        found: set[str] = set()
        names = list(keys)
        for start in range(0, len(names), 500):
            found.update(
                db.scalars(
                    select(ProcessedEvent.event_id).where(
                        ProcessedEvent.event_id.in_(names[start:start + 500])
                    )
                ).all()
            )
        return {keys[name] for name in found}

    result = validate_csv(content, products, already_imported)

    try:
        for ref, rows in result.groups.items():
            sale = Sale(
                business_id=business_id,
                user_id=owner.id,
                total_amount=Decimal("0"),
                sale_date=rows[0].sale_date,
            )
            db.add(sale)
            db.flush()

            total = Decimal("0")
            lines = []
            for row in rows:
                product = row.product
                price = row.price if row.price is not None else product.selling_price
                db.add(
                    SaleItem(
                        business_id=business_id,
                        sale_id=sale.id,
                        product_id=product.id,
                        quantity=row.quantity,
                        unit_price=price,
                        unit_cost=product.purchase_price,
                    )
                )
                total += price * row.quantity
                lines.append(
                    (
                        product.id,
                        row.quantity,
                        price,
                        product.purchase_price,
                        product.category_id,
                    )
                )

            sale.total_amount = total
            db.add(
                ProcessedEvent(
                    event_id=f"csv:{business_id}:{ref}",
                    business_id=business_id,
                    sale_id=sale.id,
                )
            )
            add_sale_to_aggregates(db, sale, lines)

        rows_imported = sum(len(rows) for rows in result.groups.values())
        rows_rejected = result.total_rows - rows_imported
        ordered = sorted(result.errors.items())
        error_text = "\n".join(f"line {line}: {message}" for line, message in ordered)

        log = ImportLog(
            business_id=business_id,
            user_id=owner.id,
            file_name=(file_name or "upload.csv")[:255],
            total_rows=result.total_rows,
            successful_rows=rows_imported,
            rejected_rows=rows_rejected,
            error_details=error_text[:MAX_ERROR_TEXT] or None,
        )
        db.add(log)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise ImportFileError("The import could not be saved. Nothing was changed.")

    db.refresh(log)

    return {
        "import_id": log.id,
        "file_name": log.file_name,
        "total_rows": result.total_rows,
        "sales_imported": len(result.groups),
        "rows_imported": rows_imported,
        "rows_rejected": rows_rejected,
        "errors": [
            {"line": line, "message": message}
            for line, message in ordered[:MAX_ERRORS_SHOWN]
        ],
        "errors_truncated": len(ordered) > MAX_ERRORS_SHOWN,
    }