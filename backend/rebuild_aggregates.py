"""Rebuild or check the daily aggregate tables.

Run:
docker compose exec backend python -m backend.rebuild_aggregates
docker compose exec backend python -m backend.rebuild_aggregates --check
"""
import argparse
import time

from sqlalchemy import select

from backend.database import SessionLocal
from backend.models import Business
from backend.services.aggregates import check_aggregates, rebuild_aggregates


def main() -> None:
    parser = argparse.ArgumentParser(description="Daily aggregate tables")
    parser.add_argument(
        "--check",
        action="store_true",
        help="only compare the aggregates with the raw data (no changes)",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        businesses = db.execute(select(Business.id, Business.name)).all()

    all_ok = True

    for business_id, name in businesses:
        start = time.perf_counter()
        if args.check:
            result = check_aggregates(db, business_id)
            ok = (
                result["day_mismatches"] == 0
                and result["product_day_mismatches"] == 0
                and result["category_day_mismatches"] == 0
            )
            all_ok = all_ok and ok
            print(
                f"[{business_id}] {name}: "
                f"{result['days_checked']} days, "
                f"{result['day_mismatches']} mismatches | "
                f"{result['product_days_checked']} product-days, "
                f"{result['product_day_mismatches']} mismatches | "
                f"{result['category_days_checked']} category-days, "
                f"{result['category_day_mismatches']} mismatches | "
                f"{'OK' if ok else 'MISMATCH'}"
            )
        else:
            rebuild_aggregates(db, business_id)
            seconds = time.perf_counter() - start
            print(f"[{business_id}] {name}: rebuilt in {seconds:.1f} s")

    if args.check:
        print(
            "RESULT:",
            "OK, aggregates match the raw data" if all_ok else "MISMATCH",
        )


if __name__ == "__main__":
    main()