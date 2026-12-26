import argparse
import json
import logging
import os
import random
import time
import uuid
from collections import Counter
from datetime import datetime, timezone

import requests
from confluent_kafka import Producer

from backend.kafka_utils import BOOTSTRAP, TOPIC, ensure_topic

API_URL = os.getenv("POS_API_URL", "http://localhost:8000")
POS_EMAIL = os.getenv("POS_EMAIL", "demo.employee@shopinsight.com")  # demo data
POS_PASSWORD = os.getenv("POS_PASSWORD", "Password123")  # demo data

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
)
log = logging.getLogger("pos-producer")


def login() -> tuple[str, dict]:
    response = requests.post(
        f"{API_URL}/auth/login",
        data={"username": POS_EMAIL, "password": POS_PASSWORD},
        timeout=10,
    )
    response.raise_for_status()
    data = response.json()
    return data["access_token"], data["user"]


def load_products(token: str) -> list[dict]:
    response = requests.get(
        f"{API_URL}/products",
        params={"limit": 200},
        headers={"Authorization": f"Bearer {token}"},
        timeout=10,
    )
    response.raise_for_status()
    return response.json()


def valid_event(user: dict, products: list[dict]) -> dict:
    chosen = random.sample(products, k=random.randint(1, min(4, len(products))))
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": "sale.created",
        "business_id": user["business_id"],
        "user_id": user["id"],
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "items": [
            {"product_id": p["id"], "quantity": random.randint(1, 3)}
            for p in chosen
        ],
    }


def invalid_event(user: dict, all_products: list[dict], usable: list[dict]):
    """Returns (event or raw bytes, kind of problem)."""
    kind = random.choice(
        [
            "empty_items",
            "negative_quantity",
            "unknown_product",
            "missing_event_id",
            "broken_json",
            "not_enough_stock",
        ]
    )
    event = valid_event(user, usable)

    if kind == "empty_items":
        event["items"] = []
    elif kind == "negative_quantity":
        event["items"][0]["quantity"] = -2
    elif kind == "unknown_product":
        event["items"][0]["product_id"] = 999_999
    elif kind == "missing_event_id":
        del event["event_id"]
    elif kind == "broken_json":
        return b'{"event_id": "broken", "items": [', kind
    elif kind == "not_enough_stock":
        small = [p for p in all_products if p["stock_quantity"] < 9_990]
        if small:
            product = random.choice(small)
            event["items"] = [
                {"product_id": product["id"], "quantity": product["stock_quantity"] + 5}
            ]
        else:
            event["items"][0]["product_id"] = 999_999
            kind = "unknown_product"

    return event, kind


def main() -> None:
    parser = argparse.ArgumentParser(description="POS event simulator")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--invalid-rate", type=float, default=0.1)
    parser.add_argument("--duplicate-rate", type=float, default=0.1)
    parser.add_argument("--delay", type=float, default=0.1)
    parser.add_argument("--min-stock", type=int, default=20)
    args = parser.parse_args()

    if not 0 <= args.invalid_rate + args.duplicate_rate <= 1:
        parser.error("invalid-rate + duplicate-rate must be between 0 and 1")

    ensure_topic(log)
    token, user = login()
    all_products = load_products(token)
    usable = [p for p in all_products if p["stock_quantity"] >= args.min_stock]
    if not usable:
        raise SystemExit("No products with enough stock. Refill stock first.")

    failures: list[str] = []

    def on_delivery(error, _message) -> None:
        if error is not None:
            failures.append(str(error))

    producer = Producer({"bootstrap.servers": BOOTSTRAP, "acks": "all"})
    key = str(user["business_id"]).encode()

    sent = Counter()
    problems = Counter()
    earlier_valid: list[dict] = []

    for _ in range(args.count):
        roll = random.random()

        if roll < args.invalid_rate:
            payload, kind = invalid_event(user, all_products, usable)
            sent["invalid"] += 1
            problems[kind] += 1
        elif earlier_valid and roll < args.invalid_rate + args.duplicate_rate:
            payload = random.choice(earlier_valid)
            sent["duplicate"] += 1
        else:
            payload = valid_event(user, usable)
            earlier_valid.append(payload)
            sent["valid"] += 1

        value = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        producer.produce(TOPIC, key=key, value=value, on_delivery=on_delivery)
        producer.poll(0)
        time.sleep(args.delay)

    producer.flush(30)

    print()
    print(f"Sent {args.count} events to topic '{TOPIC}':")
    print(f"  valid events      : {sent['valid']}")
    print(f"  repeated events   : {sent['duplicate']}")
    print(f"  invalid events    : {sent['invalid']}  {dict(problems)}")
    if failures:
        print(f"  DELIVERY FAILURES : {len(failures)} (first: {failures[0]})")
    print()
    print("Expected in the consumer logs: PROCESSED about the valid events,")
    print("DUPLICATE for the repeated events, REJECTED for the invalid events.")
    print("A valid event can still be REJECTED if its product ran out of stock.")


if __name__ == "__main__":
    main()