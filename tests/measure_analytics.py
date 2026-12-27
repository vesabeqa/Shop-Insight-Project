"""
Run (PowerShell):
  Get-Content tests/measure_analytics.py | docker compose exec -T backend python -
Run it twice and keep the second result (warm cache).
"""
import statistics
import time
import requests

BASE = "http://localhost:8000"
EMAIL = "demo.owner@shopinsight.com"  
PASSWORD = "Password123"
RUNS = 20

login = requests.post(
    f"{BASE}/auth/login",
    data={"username": EMAIL, "password": PASSWORD},
    timeout=10,
)
login.raise_for_status()
headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

categories = requests.get(f"{BASE}/categories", headers=headers, timeout=10).json()
category_id = categories[0]["id"] if categories else None

ENDPOINTS = [
    ("analytics summary", "/analytics/summary"),
    ("revenue per day", "/analytics/revenue?period=day"),
    ("revenue per month", "/analytics/revenue?period=month"),
    ("top products", "/analytics/top-products"),
    ("by category", "/analytics/by-category"),
    ("products list", "/products"),
    ("sales list", "/sales"),
    ("forecast", "/analytics/forecast"),
]
if category_id is not None:
    ENDPOINTS += [
        ("summary + category", f"/analytics/summary?category_id={category_id}"),
        ("day + category", f"/analytics/revenue?period=day&category_id={category_id}"),
        ("month + category", f"/analytics/revenue?period=month&category_id={category_id}"),
        ("top + category", f"/analytics/top-products?category_id={category_id}"),
    ]

summary = requests.get(f"{BASE}/analytics/summary", headers=headers, timeout=60)
summary.raise_for_status()
print(f"Sales in the database for this business: {summary.json()['sales_count']}")
print(f"Each endpoint is called {RUNS} times. Target: p95 < 500 ms\n")

for name, path in ENDPOINTS:
    times = []
    for _ in range(RUNS):
        start = time.perf_counter()
        response = requests.get(BASE + path, headers=headers, timeout=60)
        times.append((time.perf_counter() - start) * 1000)
        response.raise_for_status()
    times.sort()
    p95 = times[max(0, int(len(times) * 0.95) - 1)]
    verdict = "OK" if p95 < 500 else "SLOW"
    print(
        f"{name:20} avg {statistics.mean(times):7.1f} ms | "
        f"p95 {p95:7.1f} ms | max {times[-1]:7.1f} ms | {verdict}"
    )