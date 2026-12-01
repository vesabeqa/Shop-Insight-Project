"""Creates or updates stock alerts for all active products.
Run:  docker compose exec backend python -m backend.sync_alerts
"""
from sqlalchemy import select

from backend.database import SessionLocal
from backend.models import Product
from backend.services.stock import sync_stock_alert


def main() -> None:
    with SessionLocal() as db:
        products = db.scalars(
            select(Product).where(Product.is_active.is_(True))
        ).all()
        for product in products:
            sync_stock_alert(db, product)
        db.commit()
        print(f"Stock alerts synchronized for {len(products)} products.")


if __name__ == "__main__":
    main()