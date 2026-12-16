import argparse
import random
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from sqlalchemy import delete, func, insert, select
from backend.database import SessionLocal
from backend.models import Product, Sale, SaleItem, User
from backend.seed import OWNER_EMAIL
from backend.services.aggregates import rebuild_aggregates

BATCH_SIZE = 2000
HISTORY_DAYS = 365
MAX_SALES = 200_000


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic sales")
    parser.add_argument(
        "count",
        type=int,
        nargs="?",
        default=5000,
        help="number of sales to create (default 5000)",
    )
    parser.add_argument(
        "--clear",
        action="store_true",
        help="delete ALL existing sales of the demo business first",
    )
    args = parser.parse_args()
    if not 1 <= args.count <= MAX_SALES:
        parser.error(f"count must be between 1 and {MAX_SALES}")

    rng = random.Random(42)
    with SessionLocal() as db:
        owner = db.scalar(select(User).where(User.email == OWNER_EMAIL))
        if owner is None:
            print("Demo business not found. Run: python -m backend.seed")
            return

        business_id = owner.business_id
        user_ids = list(
            db.scalars(select(User.id).where(User.business_id == business_id))
        )
        products = db.execute(
            select(Product.id, Product.selling_price, Product.purchase_price)
            .where(Product.business_id == business_id, Product.is_active.is_(True))
        ).all()

        if not products:
            print("The demo business has no active products.")
            return

        if args.clear:
            db.execute(delete(Sale).where(Sale.business_id == business_id))
            db.commit()
            print("Existing sales deleted.")

        
        today = date.today()
        days = [today - timedelta(days=n) for n in range(HISTORY_DAYS, 0, -1)]
        day_weights = []
        for index, day in enumerate(days):
            trend = 1 + 0.6 * index / (HISTORY_DAYS - 1)
            weekend = 1.4 if day.weekday() >= 5 else 1.0
            day_weights.append(trend * weekend * rng.uniform(0.85, 1.15))

        popularity = [rng.uniform(0.2, 3.0) for _ in products]
        product_indexes = list(range(len(products)))
        next_id = (db.scalar(select(func.max(Sale.id))) or 0) + 1
        created = 0

        while created < args.count:
            batch = min(BATCH_SIZE, args.count - created)
            sale_rows, item_rows = [], []
            for day in rng.choices(days, weights=day_weights, k=batch):
                sale_id = next_id
                next_id += 1

                moment = datetime.combine(
                    day,
                    time(
                        rng.randint(8, 21),
                        rng.randint(0, 59),
                        rng.randint(0, 59),
                    ),
                )
                wanted = rng.choices([1, 2, 3, 4, 5], weights=[35, 30, 18, 10, 7])[0]
                picked = []
                for index in rng.choices(product_indexes, weights=popularity, k=5):
                    if index not in picked:
                        picked.append(index)
                picked = picked[:wanted]

                total = Decimal("0")
                for index in picked:
                    product_id, price, cost = products[index]
                    quantity = rng.choices([1, 2, 3, 4], weights=[50, 30, 12, 8])[0]
                    total += price * quantity
                    item_rows.append(
                        {
                            "business_id": business_id,
                            "sale_id": sale_id,
                            "product_id": product_id,
                            "quantity": quantity,
                            "unit_price": price,
                            "unit_cost": cost,
                        }
                    )

                sale_rows.append(
                    {
                        "id": sale_id,
                        "business_id": business_id,
                        "user_id": rng.choice(user_ids),
                        "total_amount": total,
                        "sale_date": moment,
                    }
                )

            db.execute(insert(Sale.__table__), sale_rows)
            db.execute(insert(SaleItem.__table__), item_rows)
            db.commit()
            created += batch
            print(f"{created}/{args.count} sales created")

        print("Rebuilding daily totals...")
        rebuild_aggregates(db, business_id)

        print("Done. Synthetic sales were added to 'Demo Market'.")


if __name__ == "__main__":
    main()