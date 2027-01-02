import streamlit as st
import requests
import os
import api_client as api

st.set_page_config(
    page_title="Shop Insight",
    page_icon="📊",
    layout="wide"
)

if not api.is_logged_in():
    st.title("Shop Insight")
    st.subheader("Business Analytics Platform")
    notice = st.session_state.pop("login_notice", None)
    if notice:
        st.warning(notice)

api_url = os.getenv("API_URL", "http://localhost:8000")

try:
    response = requests.get(
        f"{api_url}/health",
        timeout=5
    )

    if response.status_code != 200:
        st.error("Backend connection failed.")

except requests.exceptions.RequestException:
    st.error("Cannot connect to the backend.")

if not api.is_logged_in():
    login_tab, register_tab = st.tabs(["Login", "Register"])

    with login_tab:
        with st.form("login_form"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            login_clicked = st.form_submit_button("Login")

        if login_clicked:
            try:
                api.login(email.strip(), password)
                st.rerun()
            except api.ApiError as error:
                st.error(error.message)

    with register_tab:
        with st.form("register_form"):
            business_name = st.text_input("Business name")
            full_name = st.text_input("Full name")
            reg_email = st.text_input("Email", key="reg_email")
            reg_password = st.text_input(
                "Password", type="password", key="reg_password"
            )
            register_clicked = st.form_submit_button("Register")

        if register_clicked:
            try:
                api.register(
                    business_name.strip(),
                    full_name.strip(),
                    reg_email.strip(),
                    reg_password,
                )
                st.rerun()
            except api.ApiError as error:
                st.error(error.message)

else:
    user = api.current_user()

    with st.sidebar:
        st.title("Shop Insight")
        st.write(f"User: {user['full_name']}")
        st.write(f"Role: {user['role']}")

        if st.button("Logout"):
            api.logout()
            st.rerun()

        st.divider()

        if user["role"] == "owner":
            page = st.radio(
                "Navigation",
                ["Dashboard", "Products", "New Sale", "Alerts", "Import Sales", "Team"]
            )
        else:
            page = st.radio(
                "Navigation",
                ["Products", "New Sale", "Alerts"]
            )

    try:
        if page == "Dashboard":
            from views import dashboard
            dashboard.render()

        elif page == "Products":
            from views import products
            products.render()

        elif page == "New Sale":
            from views import new_sale
            new_sale.render()

        elif page == "Alerts":
            from views import alerts
            alerts.render()

        elif page == "Import Sales" and user["role"] == "owner":
            from views import import_sales
            import_sales.render()

        elif page == "Team" and user["role"] == "owner":
            from views import team
            team.render()

    except api.ApiError as error:
        if error.status_code == 401:
            api.logout("Your session expired. Please log in again.")
            st.rerun()
        st.error(error.message)
