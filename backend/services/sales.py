from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm import Session

from backend.models import ProcessedEvent, Product, Sale, SaleItem, User
from backend.schemas import SaleCreate
from backend.services.stock import sync_stock_alert
from backend.services.aggregates import add_sale_to_aggregates


class SaleError(Exception):
    def __init__(self, status_code: int, detail):
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


def create_sale(
    db: Session,
    user: User,
    data: SaleCreate,
    event_id: str | None = None,
) -> Sale:
    quantities: dict[int, int] = {}
    for item in data.items:
        quantities[item.product_id] = (
            quantities.get(item.product_id, 0) + item.quantity
        )

    try:
        
        products = db.scalars(
            select(Product)
            .where(
                Product.id.in_(list(quantities)),
                Product.business_id == user.business_id,
                Product.is_active.is_(True),
            )
            .order_by(Product.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()

        found_ids = {p.id for p in products}
        missing = sorted(set(quantities) - found_ids)
        if missing:
            raise SaleError(
                422,
                {"message": "Unknown or inactive products", "product_ids": missing},
            )

        shortages = [
            {
                "product_id": p.id,
                "name": p.name,
                "available": p.stock_quantity,
                "requested": quantities[p.id],
            }
            for p in products
            if p.stock_quantity < quantities[p.id]
        ]
        if shortages:
            raise SaleError(409, {"message": "Not enough stock", "items": shortages})

        sale = Sale(
            business_id=user.business_id,
            user_id=user.id,
            total_amount=Decimal("0"),
        )
        db.add(sale)
        db.flush()  

        if event_id:
            db.add(
                ProcessedEvent(
                    event_id=event_id,
                    business_id=user.business_id,
                    sale_id=sale.id,
                )
            )

        total = Decimal("0")
        lines = []
        for product in products:
            qty = quantities[product.id]
            db.add(
                SaleItem(
                    business_id=user.business_id,
                    sale_id=sale.id,
                    product_id=product.id,
                    quantity=qty,
                    unit_price=product.selling_price,
                    unit_cost=product.purchase_price,
                )
            )
            total += product.selling_price * qty
            lines.append(
            (
                product.id,
                qty,
                product.selling_price,
                product.purchase_price,
                product.category_id,
            )
        )
        product.stock_quantity -= qty
        sync_stock_alert(db, product)
        sale.total_amount = total
        add_sale_to_aggregates(db, sale, lines)
        db.commit()  

    except SaleError:
        db.rollback()  
        raise
    except (IntegrityError, DataError):
        db.rollback()
        raise SaleError(422, "Sale could not be saved. Check quantities and amounts")

    db.refresh(sale)
    return sale