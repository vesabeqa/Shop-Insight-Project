import streamlit as st

import api_client as api


def render():
    user = api.current_user()

    if user["role"] != "owner":
        st.error("Only the business owner can access Team.")
        return

    st.title("Team")
    st.caption("Manage your business team members.")

    st.divider()

    st.subheader("Business Owner")

    st.write(f"**Name:** {user['full_name']}")
    st.write(f"**Role:** Owner")

    st.divider()

    st.subheader("Team Members")

    try:
        employees = api.get_employees()

        if employees:
            rows = []

            for employee in employees:
                rows.append({
                    "Full Name": employee["full_name"],
                    "Email": employee["email"],
                    "Role": employee["role"].capitalize()
                })

            st.dataframe(
                rows,
                use_container_width=True,
                hide_index=True
            )

            st.caption(f"Total Employees: {len(employees)}")

        else:
            st.info("No employees added yet.")

    except api.ApiError as error:
        st.error(f"Could not load employees: {error.message}")

    st.divider()

    st.subheader("Add New Employee")

    st.caption(
        "Create a login account for a new employee."
    )

    if st.session_state.pop("employee_created", False):
        st.success("Employee created successfully!")

    with st.form("add_employee_form", clear_on_submit=True):
        full_name = st.text_input(
            "Full Name",
            placeholder="Enter employee name"
        )

        email = st.text_input(
            "Email",
            placeholder="employee@example.com"
        )

        password = st.text_input(
            "Password",
            type="password"
        )

        confirm_password = st.text_input(
            "Confirm Password",
            type="password"
        )

        submitted = st.form_submit_button(
            "Add Employee",
            type="primary"
        )

    if submitted:
        if not full_name.strip():
            st.error("Full name is required.")

        elif not email.strip():
            st.error("Email is required.")

        elif not password:
            st.error("Password is required.")

        elif password != confirm_password:
            st.error("Passwords do not match.")

        else:
            try:
                api.create_employee(
                    full_name.strip(),
                    email.strip().lower(),
                    password
                )

                st.session_state["employee_created"] = True
                st.rerun()

            except api.ApiError as error:
                st.error(error.message)

    st.divider()

    st.info(
        "Employee accounts can be created here. "
        "The complete employee list will be added "
        "when the backend supports listing users."
    )
