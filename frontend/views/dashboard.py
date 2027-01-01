from datetime import date, timedelta
from html import escape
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
        f'margin-bottom:5px;">Welcome back, {escape(first_name)}!</h1>',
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

    if group_by == "Day" and (today - start_date).days + 1 > 366:
        st.warning(
            "The daily view is limited to 366 days. "
            "Choose a shorter range or group by month."
        )
        return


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

    if series and any(float(row["revenue"]) > 0 for row in series):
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
        st.subheader("Top Products")

        metric_col, count_col = st.columns(2)

        with metric_col:
            metric_label = st.selectbox(
                "Rank by",
                ["Revenue", "Profit", "Quantity sold"],
                key="top_metric"
            )

        with count_col:
            top_count = st.slider(
                "Number of products", 3, 15, 5, key="top_count"
            )

        metric_api = {
            "Revenue": "revenue",
            "Profit": "profit",
            "Quantity sold": "quantity",
        }[metric_label]

        value_key = {
            "revenue": "revenue",
            "profit": "profit",
            "quantity": "quantity_sold",
        }[metric_api]

        top = api.top_products(
            metric_api, top_count, start_date, today, category_id
        )

        if top:
            names = [product["name"] for product in top]
            values = [float(product[value_key]) for product in top]

            fig_top = px.bar(
                x=values,
                y=names,
                orientation="h",
                labels={"x": metric_label, "y": ""}
            )

            fig_top.update_layout(
                yaxis=dict(autorange="reversed"),
                margin=dict(l=0, r=0, t=20, b=0)
            )

            st.plotly_chart(fig_top)
            st.caption(
                "Ranking for the selected dates and category. Products "
                "deactivated later still appear, because their sales are history."
            )
        else:
            st.info("No products sold in this period.")

    with right_chart:
        st.subheader("Revenue by Category")

        categories = api.by_category(start_date, today)
        total_revenue = sum(float(c["revenue"]) for c in categories)

        if categories and total_revenue > 0:
            fig_category = px.pie(
                names=[c["category_name"] for c in categories],
                values=[float(c["revenue"]) for c in categories],
                hole=0.45
            )

            fig_category.update_traces(
                textposition="inside",
                textinfo="percent+label"
            )

            fig_category.update_layout(
                showlegend=False,
                margin=dict(l=0, r=0, t=20, b=0)
            )

            st.plotly_chart(fig_category)

            category_table = pd.DataFrame([
                {
                    "Category": c["category_name"],
                    "Revenue": money(c["revenue"]),
                    "Profit": money(c["profit"]),
                    "Items": c["quantity_sold"],
                    "Share": f"{float(c['revenue']) / total_revenue * 100:.1f}%",
                }
                for c in categories
            ])

            st.dataframe(category_table, hide_index=True)
            st.caption(
                "Not affected by the category filter. Category totals "
                "use each product's current category."
            )
        else:
            st.info("No category revenue for this period.")

    st.divider()
    st.subheader("Sales Forecast")

    forecast_days = st.slider(
        "Days to forecast", 7, 90, 30, key="forecast_days"
    )

    forecast = None

    try:
        forecast = api.forecast(forecast_days, category_id)
    except api.ApiError as error:
        st.info(error.message)

    if forecast:
        real_today = date.today()

        history = api.analytics_revenue(
            "day",
            real_today - timedelta(days=59),
            real_today - timedelta(days=1),
            category_id
        )

        fig_forecast = go.Figure()

        fig_forecast.add_trace(go.Scatter(
            x=[row["period"] for row in history],
            y=[float(row["revenue"]) for row in history],
            mode="lines",
            name="Actual revenue"
        ))

        fig_forecast.add_trace(go.Scatter(
            x=[point["day"] for point in forecast["forecast"]],
            y=[float(point["revenue"]) for point in forecast["forecast"]],
            mode="lines",
            name="Forecast",
            line=dict(dash="dash")
        ))

        fig_forecast.update_layout(
            xaxis_title="Date",
            yaxis_title="Revenue (€)",
            hovermode="x unified",
            margin=dict(l=0, r=0, t=20, b=0)
        )

        st.plotly_chart(fig_forecast)

        metrics = forecast["metrics"]

        metric1, metric2, metric3 = st.columns(3)

        with metric1:
            st.metric(
                f"Forecast total ({forecast_days} days)",
                money(forecast["forecast_total"])
            )

        with metric2:
            st.metric(
                "Average error per day",
                money(metrics["mae"])
            )

        with metric3:
            st.metric(
                "Compared with a simple average",
                f"{metrics['improvement_percent']:+.0f}%"
            )

        st.caption(
            f"Model: {forecast['algorithm']}. It learns from "
            f"{forecast['trained_on_days']} days of sales and was tested on "
            f"the last {metrics['test_days']} days that it had not seen. "
            "The forecast assumes that the trend and the weekly pattern "
            "continue. Holidays, promotions and price changes are not included."
        )        

    
    st.divider()
    st.subheader("Monthly Report by Category")
    st.caption("Calculated by an Apache Spark batch job (see the README).")

    try:
        monthly_rows = api.monthly_report()
    except api.ApiError as error:
        monthly_rows = None
        st.info(error.message)

    if monthly_rows is not None and not monthly_rows:
        st.info("The monthly report is empty. Run the Spark job to generate it.")

    if monthly_rows:
        monthly_df = pd.DataFrame(monthly_rows)

        for column in ("revenue", "cost", "profit", "revenue_share_pct"):
            monthly_df[column] = monthly_df[column].astype(float)

        fig_monthly = px.bar(
            monthly_df,
            x="report_month",
            y="revenue",
            color="category_name",
            labels={
                "report_month": "Month",
                "revenue": "Revenue (€)",
                "category_name": "Category"
            }
        )

        fig_monthly.update_layout(margin=dict(l=0, r=0, t=20, b=0))
        st.plotly_chart(fig_monthly)

        latest_month = monthly_df["report_month"].max()
        latest = monthly_df[
            monthly_df["report_month"] == latest_month
        ].sort_values("category_rank")

        st.write(f"Latest month in the report: **{latest_month}**")

        st.dataframe(
            pd.DataFrame({
                "Rank": latest["category_rank"],
                "Category": latest["category_name"],
                "Revenue": [money(v) for v in latest["revenue"]],
                "Profit": [money(v) for v in latest["profit"]],
                "Share": [f"{v:.1f}%" for v in latest["revenue_share_pct"]],
                "Growth vs previous month": [
                    "-" if g is None or pd.isna(g) else f"{float(g):+.1f}%"
                    for g in latest["revenue_growth_pct"]
                ],
            }),
            hide_index=True
        )

        generated = str(monthly_rows[0]["generated_at"])[:16].replace("T", " ")

        st.caption(
            f"Generated by Spark on {generated}. The latest month may be "
            "incomplete. Growth compares with the previous month that has "
            "sales. To refresh the report, run the Spark job again."
        )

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

