from datetime import date, timedelta
from decimal import Decimal

import numpy as np
from sklearn.linear_model import Ridge
from sqlalchemy.orm import Session

from backend.services.analytics import get_revenue_series

ALGORITHM = "Ridge regression (trend, weekday, weekend x trend)"
HISTORY_DAYS = 365
MIN_HISTORY_DAYS = 60
TEST_DAYS = 28
BASELINE_DAYS = 28
MAX_HORIZON = 90


class NotEnoughData(Exception):
    """The history is too short or too old to make a useful forecast."""


def _money(value: float) -> Decimal:
    return Decimal(str(round(float(value), 2))).quantize(Decimal("0.01"))


def _features(start: date, days: list[date]) -> np.ndarray:
    rows = []
    for day in days:
        trend = (day - start).days / 365.0
        weekday = [1.0 if day.weekday() == i else 0.0 for i in range(7)]
        weekend = 1.0 if day.weekday() >= 5 else 0.0
        rows.append([trend, *weekday, trend * weekend])
    return np.array(rows)


def build_forecast(
    db: Session,
    business_id: int,
    horizon: int,
    category_id: int | None = None,
    today: date | None = None,
) -> dict:
    today = today or date.today()
    history_end = today - timedelta(days=1) 
    history_start = history_end - timedelta(days=HISTORY_DAYS - 1)

    series = get_revenue_series(
        db, business_id, "day", history_start, history_end, category_id
    )
    days = [date.fromisoformat(point["period"]) for point in series]
    revenue = np.array([float(point["revenue"]) for point in series])

    first_sale = next((i for i, value in enumerate(revenue) if value > 0), None)
    if first_sale is None:
        raise NotEnoughData("There are no sales to learn from.")
    days, revenue = days[first_sale:], revenue[first_sale:]

    if len(days) < MIN_HISTORY_DAYS:
        raise NotEnoughData(
            f"At least {MIN_HISTORY_DAYS} days of sales history are needed "
            f"(found {len(days)})."
        )
    if revenue[-7:].sum() == 0:
        raise NotEnoughData(
            "There are no sales in the last 7 days. "
            "The forecast needs data up to yesterday."
        )

    features = _features(days[0], days)

    x_train, y_train = features[:-TEST_DAYS], revenue[:-TEST_DAYS]
    x_test, y_test = features[-TEST_DAYS:], revenue[-TEST_DAYS:]

    tested = Ridge(alpha=1.0).fit(x_train, y_train)
    predicted = np.clip(tested.predict(x_test), 0, None)
    mae = float(np.mean(np.abs(y_test - predicted)))

    baseline = np.full(TEST_DAYS, y_train[-BASELINE_DAYS:].mean())
    baseline_mae = float(np.mean(np.abs(y_test - baseline)))

    positive = y_test > 0
    mape = (
        float(np.mean(np.abs(y_test[positive] - predicted[positive]) / y_test[positive]) * 100)
        if positive.any()
        else 0.0
    )
    improvement = (1 - mae / baseline_mae) * 100 if baseline_mae > 0 else 0.0

    final = Ridge(alpha=1.0).fit(features, revenue)
    future_days = [history_end + timedelta(days=i) for i in range(1, horizon + 1)]
    future = np.clip(final.predict(_features(days[0], future_days)), 0, None)

    return {
        "algorithm": ALGORITHM,
        "trained_on_days": len(days),
        "history_end": history_end,
        "metrics": {
            "mae": _money(mae),
            "mape_percent": round(mape, 1),
            "baseline_mae": _money(baseline_mae),
            "improvement_percent": round(improvement, 1),
            "test_days": TEST_DAYS,
        },
        "forecast_total": _money(future.sum()),
        "forecast": [
            {"day": day, "revenue": _money(value)}
            for day, value in zip(future_days, future)
        ],
    }