import streamlit as st
import pandas as pd

import api_client as api


def render():
    st.title("Stock Alerts")
    st.caption("Monitor and manage low stock alerts.")

    st.divider()

    user = api.current_user()
    is_owner = str(user.get("role", "")).lower() == "owner"

    # Filters
    col1, col2 = st.columns(
        [3, 1],
        vertical_alignment="bottom"
    )

    with col1:
        status = st.selectbox(
            "Alert Status",
            ["Active Alerts", "Resolved Alerts"]
        )

    with col2:
        if st.button(
            "Refresh",
            use_container_width=True
        ):
            st.rerun()

    resolved = status == "Resolved Alerts"

    # Load alerts from backend
    try:
        alerts = api.get_alerts(resolved=resolved)
    except api.ApiError as error:
        st.error(
            f"Could not load alerts: {error.message}"
        )
        return

    if isinstance(alerts, dict):
        alerts = alerts.get("items", [])

    if not isinstance(alerts, list):
        st.error("Unexpected alerts response.")
        return

    st.markdown("<div style='height: 20px;'></div>",
                unsafe_allow_html=True)

    # Summary
    col1, col2 = st.columns(2)

    with col1:
        st.metric(
            "Displayed Alerts",
            len(alerts)
        )

    with col2:
        st.metric(
            "Status",
            "Resolved" if resolved else "Active"
        )

    st.divider()
    st.subheader("Alert List")

    if not alerts:
        if resolved:
            st.info("No resolved alerts found.")
        else:
            st.success("No active stock alerts.")
        return

    try:
        products = api.get_all_products()
    except api.ApiError as error:
        st.error(f"Could not load product stock: {error.message}")
        return

    products_by_id = {
        product["id"]: product
        for product in products
    }

    # Display alerts
    rows = []

    for alert in alerts:
        product = products_by_id.get(alert.get("product_id"), {})

        rows.append({
            "Alert ID": alert.get("id"),
            "Product": (
                product.get("name")
                or alert.get("product_name")
                or f"Product ID: {alert.get('product_id', 'N/A')}"
            ),
            "Current Stock": product.get(
                "stock_quantity", "N/A"
            ),
            "Threshold": product.get(
                "low_stock_threshold", "N/A"
            ),
            "Created At": (
                alert.get("created_at")
                or alert.get("triggered_at")
                or "N/A"
            )
        })

    df = pd.DataFrame(rows)

    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True
    )

    # Resolve alerts - Owner only
    if not is_owner or resolved:
        return

    st.divider()
    st.subheader("Resolve Alert")

    st.caption(
        "Select an alert to mark it as resolved."
    )

    alert_options = {}

    for alert in alerts:
        alert_id = alert.get("id")

        if alert_id is None:
            continue

        product_name = (
            alert.get("product_name")
            or alert.get("name")
            or f"Product ID: {alert.get('product_id', 'N/A')}"
        )

        label = f"{product_name} (Alert ID: {alert_id})"
        alert_options[label] = alert_id

    if not alert_options:
        st.info("No alerts available to resolve.")
        return

    selected_alert = st.selectbox(
        "Select Alert",
        list(alert_options.keys())
    )

    confirm = st.checkbox(
        "I confirm that I want to resolve this alert"
    )

    if st.button(
        "Resolve Alert",
        disabled=not confirm,
        type="primary"
    ):
        alert_id = alert_options[selected_alert]

        try:
            api.resolve_alert(alert_id)

            st.success(
                "Alert resolved successfully!"
            )
            st.rerun()

        except api.ApiError as error:
            st.error(
                f"Could not resolve alert: {error.message}"
            )
