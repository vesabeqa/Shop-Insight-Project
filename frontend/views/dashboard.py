from datetime import date, timedelta
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

import api_client as api
from ui_helpers import money


def render():
    
    user = api.current_user()
    first_name = user["full_name"].split()[0]

    st.markdown(
        '<p style="color:#A78BFA;font-size:14px;'
        'font-weight:700;letter-spacing:2px;'
        'margin-bottom:5px;">SHOP INSIGHT / ANALYTICS</p>',
        unsafe_allow_html=True
    )

    st.markdown(
        f'<h1 style="font-size:34px;font-weight:700;'
        f'margin-bottom:5px;">Welcome back, {first_name}!</h1>',
        unsafe_allow_html=True
    )

    st.caption(
        "Here's an overview of your business performance."
    )

    today = date.today()

    periods = {
        "Last 7 days": 7,
        "Last 30 days": 30,
        "Last 90 days": 90,
        "Last 12 months": 365,
    }

    category_list = api.get_categories()

    category_options = {
        category["name"]: category["id"]
        for category in category_list
    }

    st.markdown("##### Filters")

    filter1, filter2, filter3, filter4 = st.columns(
        [2, 2, 2, 1],
        vertical_alignment="bottom"
    )

    with filter1:
        selected_period = st.selectbox(
            "Time Period",
            list(periods.keys()) + ["Custom"],
            index=1
        )

    with filter2:
        group_by = st.selectbox(
            "Group By",
            ["Day", "Month"],
            index=1 if selected_period == "Last 12 months" else 0
        )

    with filter3:
        selected_category = st.selectbox(
            "Category",
            ["All Categories"] + list(category_options.keys())
        )

    with filter4:
        if st.button("Refresh", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    category_id = category_options.get(selected_category)

    if selected_period == "Custom":
        selected_dates = st.date_input(
            "Choose Date Range",
            value=(today - timedelta(days=29), today),
            max_value=today
        )

        if len(selected_dates) != 2:
            st.info("Please select both dates.")
            return

        start_date, today = selected_dates

    else:
        start_date = today - timedelta(
            days=periods[selected_period] - 1
        )


    summary = api.analytics_summary(
        start_date, today, category_id
    )

    st.markdown("<div style='height: 48px;'></div>", unsafe_allow_html=True)
    
    col1, col2, col3 = st.columns(3)


    st.markdown("""
<style>
div[data-testid="stMetric"] {
    background-color: #211D2C;
    border: 1px solid #51416D;
    border-radius: 14px;
    padding: 18px 20px;
}

div[data-testid="stMetricLabel"] {
    color: #C2ABD9;
}

div[data-testid="stMetricValue"] {
    color: #FFFFFF;
}
</style>
    """, unsafe_allow_html=True)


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
        group_by.lower(), start_date, today, category_id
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

        report = pd.DataFrame(series)

        report = report[
            ["period", "revenue", "cost", "profit"]
        ]

        report = report.rename(columns={
            "period": "Date",
            "revenue": "Revenue",
            "cost": "Cost",
            "profit": "Profit"
        })

        st.download_button(
            label="Download CSV",
            data=report.to_csv(index=False),
            file_name="revenue_report.csv",
            mime="text/csv"
        )

    else:
        st.info("No sales data for this period.")

    st.divider()

    left_chart, right_chart = st.columns(2, gap="large")

    with left_chart:
        st.subheader("Top 5 Best-Selling Products")

        top = api.top_products(
            "quantity", 5, start_date, today, category_id
        )

        if top:
            names = [product["name"] for product in top]
            quantities = [
                product["quantity_sold"] for product in top
            ]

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
                yaxis=dict(autorange="reversed"),
                margin=dict(l=0, r=0, t=20, b=0)
            )

            st.plotly_chart(
                fig_top,
                use_container_width=True
            )
        else:
            st.info("No products sold in this period.")

    with right_chart:
        st.subheader("Revenue by Category")

        categories = api.by_category(start_date, today)

        if categories:
            names = [
                category["category_name"]
                for category in categories
            ]
            revenues = [
                float(category["revenue"])
                for category in categories
            ]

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

                fig_category.update_layout(
                    margin=dict(l=0, r=0, t=20, b=0)
                )

                st.plotly_chart(
                    fig_category,
                    use_container_width=True
                )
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


    st.divider()

    with st.expander("About These Numbers"):
        st.write(
            "Revenue: Total income from product sales."
        )

        st.write(
            "Profit: Revenue minus the purchase cost "
            "of products sold."
        )

        st.write(
            "Margin: Percentage of revenue remaining "
            "as profit before other business expenses."
        )

        st.write(
            "Sales: Total number of recorded sales."
        )

        st.write(
            "Items Sold: Total quantity of products sold."
        )

        st.write(
            "Average Sale: Average revenue per sale."
        )

        st.info(
            "The demo business uses synthetic sales data "
            "for testing. Rent, salaries and other business "
            "expenses are not included in profit."
        )

