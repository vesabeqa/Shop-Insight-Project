from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import Product, StockAlert


def _message(product: Product) -> str:
    return (
        f"Low stock: {product.name} has {product.stock_quantity} left "
        f"(threshold {product.low_stock_threshold})"
    )


def sync_stock_alert(db: Session, product: Product) -> None:
    open_alerts = db.scalars(
        select(StockAlert).where(
            StockAlert.business_id == product.business_id,
            StockAlert.product_id == product.id,
            StockAlert.is_resolved.is_(False),
        )
    ).all()

    is_low = product.stock_quantity <= product.low_stock_threshold

    if is_low and not open_alerts:
        db.add(
            StockAlert(
                business_id=product.business_id,
                product_id=product.id,
                message=_message(product),
            )
        )
    elif is_low:
        for alert in open_alerts:
            alert.message = _message(product)
    else:
        for alert in open_alerts:
            alert.is_resolved = True