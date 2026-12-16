"""Prints the analytics results as stable JSON, to compare before/after a change.

Run (PowerShell):
  Get-Content tests/snapshot_analytics.py | docker compose exec -T backend python - | Out-File -Encoding utf8 before.json
Do not add or change sales between the two snapshots.
"""
import json

import requests

BASE = "http://localhost:8000"
EMAIL = "demo.owner@shopinsight.com"  # demo data from seed.py
PASSWORD = "Password123"

PATHS = [
    "/analytics/summary",
    "/analytics/summary?date_from=2026-06-01&date_to=2026-06-30",
    "/analytics/revenue?period=month",
    "/analytics/revenue?period=day&date_from=2026-06-01&date_to=2026-06-30",
    "/analytics/top-products?metric=revenue&limit=10",
    "/analytics/top-products?metric=quantity&limit=10",
    "/analytics/top-products?metric=profit&limit=10&category_id=1",
    "/analytics/by-category",
]

login = requests.post(
    f"{BASE}/auth/login",
    data={"username": EMAIL, "password": PASSWORD},
    timeout=10,
)
login.raise_for_status()
headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

result = {}
for path in PATHS:
    response = requests.get(BASE + path, headers=headers, timeout=60)
    result[path] = {"status": response.status_code, "body": response.json()}

print(json.dumps(result, indent=1, sort_keys=True))