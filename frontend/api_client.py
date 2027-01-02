import os

import requests
import streamlit as st


API_URL = os.getenv("API_URL", "http://localhost:8000")
TIMEOUT = 30
PAGE_SIZE = 200
MAX_PAGES = 25


class ApiError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _message(response):
    try:
        body = response.json()
    except ValueError:
        return f"Request failed ({response.status_code})"

    detail = body.get("detail") if isinstance(body, dict) else None

    if isinstance(detail, str):
        return detail

    if isinstance(detail, dict):
        message = detail.get("message", "Request failed")
        items = detail.get("items")

        if items:
            parts = [
                f"{item['name']} (available {item['available']}, "
                f"requested {item['requested']})"
                for item in items
            ]
            message += ": " + "; ".join(parts)

        product_ids = detail.get("product_ids")
        if product_ids:
            message += f" (product ids: {product_ids})"

        return message

    if isinstance(detail, list):
        parts = []
        for error in detail:
            location = ".".join(
                str(part)
                for part in error.get("loc", [])
                if part not in ("body", "query")
            )
            reason = error.get("msg", "invalid value")
            parts.append(f"{location}: {reason}" if location else reason)

        return "Invalid data: " + "; ".join(parts)

    return f"Request failed ({response.status_code})"


def request(
    method, path, *, params=None, json=None, data=None,
    files=None, timeout=TIMEOUT, auth=True
):
    headers = {}

    if auth:
        token = st.session_state.get("token")
        if token:
            headers["Authorization"] = f"Bearer {token}"

    try:
        response = requests.request(
            method,
            f"{API_URL}{path}",
            params=params,
            json=json,
            data=data,
            files=files,
            headers=headers,
            timeout=timeout,
        )
    except requests.exceptions.RequestException as exc:
        raise ApiError(
            0, "Cannot reach the server. Check that backend is running."
        ) from exc

    if response.status_code >= 400:
        raise ApiError(response.status_code, _message(response))

    if method.upper() != "GET":
        st.cache_data.clear()

    if response.status_code == 204 or not response.content:
        return None

    return response.json()


# LOGIN AND USERS

def is_logged_in():
    return bool(st.session_state.get("token"))


def current_user():
    return st.session_state["user"]


def logout(notice=None):
    st.session_state.clear()
    st.cache_data.clear()
    if notice:
        st.session_state["login_notice"] = notice


def login(email, password):
    result = request(
        "POST",
        "/auth/login",
        data={"username": email, "password": password},
        auth=False,
    )
    st.session_state["token"] = result["access_token"]
    st.session_state["user"] = result["user"]


def register(business_name, full_name, email, password):
    request(
        "POST",
        "/auth/register",
        json={
            "business_name": business_name,
            "full_name": full_name,
            "email": email,
            "password": password,
        },
        auth=False,
    )
    login(email, password)


def create_employee(full_name, email, password):
    return request(
        "POST",
        "/auth/users",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
        },
    )

def get_employees():
    return request("GET", "/auth/users")


# CATEGORIES

def get_categories():
    return request("GET", "/categories")


def create_category(name):
    return request("POST", "/categories", json={"name": name})


def rename_category(category_id, name):
    return request(
        "PUT", f"/categories/{category_id}", json={"name": name}
    )


def delete_category(category_id):
    return request("DELETE", f"/categories/{category_id}")


# PRODUCTS

def get_all_products(search=None, category_id=None, include_inactive=False):
    products = []

    for page_number in range(MAX_PAGES):
        page = request(
            "GET",
            "/products",
            params={
                "search": search,
                "category_id": category_id,
                "include_inactive": include_inactive,
                "limit": PAGE_SIZE,
                "offset": page_number * PAGE_SIZE,
            },
        )
        products.extend(page)

        if len(page) < PAGE_SIZE:
            break

    return products


def create_product(payload):
    return request("POST", "/products", json=payload)


def update_product(product_id, payload):
    # Backend uses PATCH, not PUT.
    return request(
        "PATCH", f"/products/{product_id}", json=payload
    )


def delete_product(product_id):
    return request("DELETE", f"/products/{product_id}")


def get_low_stock():
    return request("GET", "/products/low-stock")


# SALES AND ALERTS

def create_sale(items):
    return request("POST", "/sales", json={"items": items})


def get_alerts(resolved=False):
    return request(
        "GET",
        "/alerts",
        params={"resolved": resolved, "limit": PAGE_SIZE},
    )


def resolve_alert(alert_id):
    return request("PATCH", f"/alerts/{alert_id}/resolve")


# ANALYTICS

@st.cache_data(ttl=30, show_spinner=False)
def _cached_get(token, path, params):
    return request("GET", path, params=dict(params))


def _cached(path, **params):
    key = tuple(
        sorted(
            (name, str(value))
            for name, value in params.items()
            if value is not None
        )
    )
    token = st.session_state.get("token", "")
    return _cached_get(token, path, key)


def analytics_summary(date_from, date_to, category_id=None):
    return _cached(
        "/analytics/summary",
        date_from=date_from,
        date_to=date_to,
        category_id=category_id,
    )


def analytics_revenue(period, date_from, date_to, category_id=None):
    return _cached(
        "/analytics/revenue",
        period=period,
        date_from=date_from,
        date_to=date_to,
        category_id=category_id,
    )


def top_products(metric, limit, date_from, date_to, category_id=None):
    return _cached(
        "/analytics/top-products",
        metric=metric,
        limit=limit,
        date_from=date_from,
        date_to=date_to,
        category_id=category_id,
    )


def by_category(date_from, date_to):
    return _cached(
        "/analytics/by-category",
        date_from=date_from,
        date_to=date_to,
    )

def forecast(days, category_id=None):
    return _cached(
        "/analytics/forecast",
        days=days,
        category_id=category_id,
    )

def monthly_report():
    return _cached("/analytics/monthly-report")

# IMPORT

def import_sales(file_name, content):
    return request(
        "POST",
        "/imports/sales",
        files={"file": (file_name, content, "text/csv")},
        timeout=180,
    )


def get_imports():
    return request("GET", "/imports")


def get_import(import_id):
    return request("GET", f"/imports/{import_id}")