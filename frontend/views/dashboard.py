from datetime import date, timedelta
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

import api_client as api
from ui_helpers import money


def render():
    st.header("Dashboard")
    st.write("Sales and Business Analytics")

    st.info("Dashboard is ready for analytics integration.")

    today = date.today()
    start_date = today - timedelta(days=30)

    summary = api.analytics_summary(start_date, today)

    
    col1, col2, col3 = st.columns(3)

    with col1:
        st.metric(
            label="Total Revenue",
            value=money(summary["revenue"])
        )

    with col2:
        st.metric(
            label="Total Profit",
            value=money(summary["profit"])
        )

    with col3:
        st.metric(
            label="Total Sales",
            value=summary["sales_count"]
        )

    col4, col5, col6 = st.columns(3)

    with col4:
        st.metric(
            label="Items Sold",
            value=summary["items_sold"]
        )

    with col5:
        revenue = float(summary["revenue"])
        profit = float(summary["profit"])

        margin = (profit / revenue * 100) if revenue > 0 else 0

        st.metric(
            label="Margin (%)",
            value=f"{margin:.2f}%"
        )

    with col6:
        st.metric(
            label="Average Sale",
            value=money(summary["average_sale_value"])
        )

    
    st.divider()
    st.subheader("Revenue and Profit over Time")

    series = api.analytics_revenue(
        "day", start_date, today
    )

    if series:
        dates = [row["period"] for row in series]
        revenues = [float(row["revenue"]) for row in series]
        profits = [float(row["profit"]) for row in series]

        fig = go.Figure()

        fig.add_trace(go.Scatter(
            x=dates,
            y=revenues,
            mode="lines",
            name="Revenue"
        ))

        fig.add_trace(go.Scatter(
            x=dates,
            y=profits,
            mode="lines",
            name="Profit"
        ))

        fig.update_layout(
            xaxis_title="Date",
            yaxis_title="Amount (€)",
            hovermode="x unified"
        )

        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No sales data for this period.")


    st.divider()
    st.subheader("Top 5 Best-Selling Products")

    top = api.top_products(
        "quantity", 5, start_date, today
    )

    if top:
        names = [product["name"] for product in top]
        quantities = [product["quantity_sold"] for product in top]

        fig_top = px.bar(
            x=quantities,
            y=names,
            orientation="h",
            labels={
                "x": "Quantity Sold",
                "y": "Product"
            }
        )

        fig_top.update_layout(
            yaxis=dict(autorange="reversed")
        )

        st.plotly_chart(fig_top, use_container_width=True)
    else:
        st.info("No products sold in this period.")


    st.divider()
    st.subheader("Revenue by Category")

    categories = api.by_category(start_date, today)

    if categories:
        names = [category["category_name"] for category in categories]
        revenues = [float(category["revenue"]) for category in categories]

        if sum(revenues) > 0:
            fig_category = px.pie(
                names=names,
                values=revenues,
                hole=0.45
            )

            fig_category.update_traces(
                textposition="inside",
                textinfo="percent+label"
            )

            st.plotly_chart(fig_category, use_container_width=True)
        else:
            st.info("No category revenue for this period.")
    else:
        st.info("No category data available.")


    st.divider()
    st.subheader("Low Stock Products")

    low_stock = api.get_low_stock()

    if low_stock:
        rows = []

        for product in low_stock:
            rows.append({
                "Product": product["name"],
                "Current Stock": product["stock_quantity"],
                "Threshold": product["low_stock_threshold"]
            })

        st.dataframe(
            rows,
            use_container_width=True,
            hide_index=True
        )
    else:
        st.success("All products have sufficient stock.")
