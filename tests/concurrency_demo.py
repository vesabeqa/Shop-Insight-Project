"""Sends parallel sales for ONE product to prove stock never goes negative.

Run (PowerShell):
  Get-Content tests/concurrency_demo.py | docker compose exec -T backend python -
  
Best used on a product with low stock (e.g. White Bread, stock 3).
"""
import threading

import requests

BASE = "http://localhost:8000"
EMAIL = "demo.owner@shopinsight.com"  
PASSWORD = "Password123"
PRODUCT_NAME = "White Bread"

login = requests.post(
    f"{BASE}/auth/login",
    data={"username": EMAIL, "password": PASSWORD},
    timeout=10,
)
login.raise_for_status()
headers = {"Authorization": f"Bearer {login.json()['access_token']}"}


def find_product() -> dict:
    products = requests.get(f"{BASE}/products", headers=headers, timeout=10).json()
    return next(p for p in products if p["name"] == PRODUCT_NAME)


product = find_product()
start_stock = product["stock_quantity"]
attempts = min(start_stock + 3, 60)
results: list[int] = []
lock = threading.Lock()


def buy_one() -> None:
    response = requests.post(
        f"{BASE}/sales",
        headers=headers,
        json={"items": [{"product_id": product["id"], "quantity": 1}]},
        timeout=60,
    )
    with lock:
        results.append(response.status_code)


threads = [threading.Thread(target=buy_one) for _ in range(attempts)]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()

end_stock = find_product()["stock_quantity"]
sold = results.count(201)
rejected = results.count(409)

print(f"Product: {PRODUCT_NAME}")
print(f"Stock before: {start_stock} | parallel attempts: {attempts}")
print(f"Accepted (201): {sold} | rejected for no stock (409): {rejected}")
print(f"Stock after: {end_stock}")

expected_sold = min(start_stock, attempts)
if sold == expected_sold and end_stock == start_stock - sold and end_stock >= 0:
    print("PASS: no overselling, stock is consistent.")
else:
    print("FAIL: inconsistent result. Investigate.")