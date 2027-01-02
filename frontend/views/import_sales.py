import pandas as pd
import streamlit as st

import api_client as api

TEMPLATE = """sale_ref,sale_date,product,quantity,unit_price
S-1001,2026-12-20 10:15,Cola 0.5L,2,1.00
S-1001,2026-12-20 10:15,Milk 1L,1,1.20
S-1002,2026-12-21,Croissant,4,
"""


def render():
    user = api.current_user()

    if str(user.get("role", "")).lower() != "owner":
        st.error("Only the business owner can import sales.")
        return

    st.title("Import Sales")
    st.caption("Import past sales from a CSV file.")

    st.divider()

    with st.expander("File format"):
        st.markdown(
            "- One line per product of a sale. Lines with the same "
            "`sale_ref` are one sale.\n"
            "- Columns: `sale_ref`, `sale_date` (2026-12-31 or 2026-12-31 14:30), "
            "`product` (the exact name), `quantity`, `unit_price` (optional: "
            "the current price is used when empty).\n"
            "- A sale is imported only if all its lines are valid. Invalid "
            "lines are rejected and listed with the reason.\n"
            "- Importing the same `sale_ref` again is ignored.\n"
            "- Imported sales do not change the stock, because they already "
            "happened.\n"
            "- Maximum 5000 lines and 2 MB. Comma or semicolon separated, UTF-8."
        )

    st.download_button(
        "Download template",
        TEMPLATE,
        file_name="sales_import_template.csv",
        mime="text/csv"
    )

    uploaded = st.file_uploader("Choose a CSV file", type=["csv"])

    if uploaded is not None:
        st.caption(f"{uploaded.name} ({uploaded.size:,} bytes)")

        if st.button("Import file", type="primary"):
            try:
                with st.spinner("Importing..."):
                    result = api.import_sales(uploaded.name, uploaded.getvalue())
            except api.ApiError as error:
                st.error(f"Import failed: {error.message}")
            else:
                _show_result(result)

    st.divider()
    st.subheader("Import History")

    try:
        history = api.get_imports()
    except api.ApiError as error:
        st.error(error.message)
        return

    if not history:
        st.info("No imports yet.")
        return

    st.dataframe(
        pd.DataFrame([
            {
                "ID": item["id"],
                "File": item["file_name"],
                "Lines": item["total_rows"],
                "Imported": item["successful_rows"],
                "Rejected": item["rejected_rows"],
                "Date": str(item.get("imported_at") or "")[:16].replace("T", " "),
            }
            for item in history
        ]),
        hide_index=True
    )

    options = {f"#{item['id']} {item['file_name']}": item["id"] for item in history}
    selected = st.selectbox("Show the rejected lines of an import", list(options))

    try:
        detail = api.get_import(options[selected])
    except api.ApiError as error:
        st.error(error.message)
        return

    if detail.get("error_details"):
        st.code(detail["error_details"])
    else:
        st.success("No rejected lines in this import.")


def _show_result(result):
    if result["rows_imported"] > 0:
        st.success(
            f"{result['sales_imported']} sales were imported "
            f"({result['rows_imported']} lines)."
        )
    else:
        st.warning("No sale was imported.")

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric("Lines in the file", result["total_rows"])
    with col2:
        st.metric("Sales imported", result["sales_imported"])
    with col3:
        st.metric("Lines imported", result["rows_imported"])
    with col4:
        st.metric("Lines rejected", result["rows_rejected"])

    if result["errors"]:
        st.write("Rejected lines:")
        st.dataframe(
            pd.DataFrame([
                {"Line": error["line"], "Problem": error["message"]}
                for error in result["errors"]
            ]),
            hide_index=True
        )

        if result["errors_truncated"]:
            st.caption(
                "Only the first errors are shown. "
                "The full list is in the import history."
            )