# Performance evidence

- Machine: (CPU, RAM, Windows, Docker Desktop with WSL 2)
- Database: MySQL 8.4, 100,000 synthetic sales (about 218,000 sale_items),
generated with `backend/seed_sales.py` (fixed seed 42)
- Method: `tests/measure_analytics.py`, 20 calls per endpoint.
Target: p95 &lt; 500 ms. Values are avg / p95 in ms.
Run 1 is the first measurement; the others are second runs (warm cache).

| Endpoint | 1. Original | 2. Query rewrite + index | 3. Daily totals | 4. + category totals |
|---|---|---|---|---|
| analytics summary | 808 / 896 | 506 / 604 | 24 / 30 | |
| revenue per day | 194 / 285 | 369 / 432 | 25 / 32 | |
| revenue per month | 1235 / 1564 | 800 / 894 | 23 / 29 | |
| top products | 1240 / 1466 | 1075 / 1229 | 48 / 75 | |
| by category | 1333 / 1559 | 1070 / 1227 | 29 / 36 | |
| products list | 29 / 49 | 18 / 20 | 25 / 34 | |
| sales list | 81 / 131 | 33 / 36 | 43 / 86 | |
| summary + category | not measured | not measured | 13.6 / 15.1 / 15.5 ms | OK |
| day + category | not measured | not measured | 12.8 / 15.7 / 16.2 ms | OK |
| month + category | not measured | not measured | 13.9 / 15.0 / 15.9 ms | OK |
| top + category | not measured | not measured | 15.3 / 16.6 / 17.2 ms | OK |
Products list and sales list were not changed; their small differences
between runs are measurement noise (other processes, cache state).

## Bottleneck found
Every analytics request aggregated about 218,000 sold rows. At about
7 microseconds per row (EXPLAIN ANALYZE: 160 ms for 21,626 rows), a
full-year query needs more than one second.

## Step 2: query rewrite and covering index
Removing the per-row join with `products` helped (for example summary
896 to 604 ms p95). EXPLAIN ANALYZE showed that the optimizer did not use
the new covering index, so most of the gain came from the rewrite. The
cost still grew with the number of sales, and four endpoints stayed above
500 ms.

## Step 3: daily totals
`daily_totals` and `daily_product_sales` are updated in the same
transaction as every sale. Reads depend on days x products, not on the
number of sales. Only month + category (live query) stayed above 500 ms.

## Step 4: category totals
`daily_category_sales` gives an exact number of sales that contain a
category, so category filters are also read from small tables.

## Trade-offs
- Three extra writes for every sale, and extra storage.
- Controlled denormalization (derived data). `sales` and `sale_items`
stay the source of truth.
- Totals can be rebuilt (`python -m backend.rebuild_aggregates`) and
verified against the raw data (`--check`).

- A product that changes category triggers a rebuild of the category totals.

## Limits
Every sale locks the daily total rows of its business, so sales of the
same business are written one after another. This is fine for a small
shop, but not for very high write rates.