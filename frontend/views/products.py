import pandas as pd
import streamlit as st

import api_client as api
from ui_helpers import price_payload, set_flash, show_flash

MAX_STOCK = 1_000_000


def render():
    user = api.current_user()
    is_owner = str(user.get("role", "")).lower() == "owner"

    show_flash()
    st.title("Products")
    st.caption("Manage and view your business products.")

    st.divider()

    try:
        categories = api.get_categories()
    except api.ApiError as error:
        st.error(f"Could not load categories: {error.message}")
        return

    category_names = {
        category["id"]: category["name"] for category in categories
    }

    st.subheader("Product List")

    col1, col2, col3 = st.columns([3, 2, 2], vertical_alignment="bottom")

    with col1:
        search = st.text_input(
            "Search Products",
            placeholder="Search by product name"
        )

    with col2:
        category_filter = st.selectbox(
            "Filter by Category",
            [None] + list(category_names),
            format_func=lambda cid: (
                "All Categories" if cid is None else category_names[cid]
            )
        )

    with col3:
        show_inactive = st.checkbox(
            "Show deactivated products",
            disabled=not is_owner
        )

    try:
        products = api.get_all_products(
            search=search.strip() or None,
            category_id=category_filter,
            include_inactive=show_inactive and is_owner
        )
    except api.ApiError as error:
        st.error(f"Could not load products: {error.message}")
        return

    if products:
        rows = []

        for product in products:
            rows.append({
                "ID": product["id"],
                "Product": product["name"],
                "Category": category_names.get(
                    product.get("category_id"), "No category"
                ),
                "Purchase Price": float(product["purchase_price"]),
                "Selling Price": float(product["selling_price"]),
                "Stock": product["stock_quantity"],
                "Low Stock Threshold": product["low_stock_threshold"],
                "Low Stock": (
                    "Yes"
                    if product["stock_quantity"]
                    <= product["low_stock_threshold"]
                    else ""
                ),
                "Status": (
                    "Active" if product["is_active"] else "Deactivated"
                )
            })

        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.caption(f"Total products: {len(products)}")
    else:
        st.info("No products found.")

    if not is_owner:
        return

    st.divider()

    add_tab, edit_tab, category_tab = st.tabs(
        ["Add Product", "Edit / Deactivate", "Categories"]
    )

    with add_tab:
        _add_product(categories, category_names)

    with edit_tab:
        _edit_product(products, categories, category_names)

    with category_tab:
        _manage_categories(categories)


def _category_select(label, categories, names, current=None, key=None):
    options = [None] + [category["id"] for category in categories]
    index = options.index(current) if current in options else 0

    return st.selectbox(
        label,
        options,
        index=index,
        format_func=lambda cid: (
            "No category" if cid is None else names[cid]
        ),
        key=key
    )


def _add_product(categories, names):
    with st.form("add_product_form", clear_on_submit=True):
        name = st.text_input("Product Name")
        description = st.text_area("Description")

        category_id = _category_select(
            "Product Category", categories, names, key="add_category"
        )

        col1, col2 = st.columns(2)
        with col1:
            purchase_price = st.number_input(
                "Purchase Price (€)", min_value=0.0, step=0.10,
                format="%.2f"
            )
        with col2:
            selling_price = st.number_input(
                "Selling Price (€)", min_value=0.0, step=0.10,
                format="%.2f"
            )

        col3, col4 = st.columns(2)
        with col3:
            stock_quantity = st.number_input(
                "Stock Quantity", min_value=0, max_value=MAX_STOCK,
                value=0, step=1
            )
        with col4:
            low_stock_threshold = st.number_input(
                "Low Stock Threshold", min_value=0, max_value=MAX_STOCK,
                value=5, step=1
            )

        submitted = st.form_submit_button("Add Product")

    if not submitted:
        return

    if not name.strip():
        st.error("Product name is required.")
        return

    try:
        api.create_product({
            "name": name.strip(),
            "description": description.strip() or None,
            "category_id": category_id,
            "purchase_price": price_payload(purchase_price),
            "selling_price": price_payload(selling_price),
            "stock_quantity": int(stock_quantity),
            "low_stock_threshold": int(low_stock_threshold)
        })
    except api.ApiError as error:
        st.error(f"Could not add product: {error.message}")
        return

    set_flash(f"Product '{name.strip()}' added successfully.")
    st.rerun()


def _edit_product(products, categories, names):
    if not products:
        st.info("No products to edit.")
        return

    st.caption(
        "Deactivated products appear here only when "
        "'Show deactivated products' is checked."
    )

    options = {
        f"{p['name']} (ID: {p['id']})"
        + ("" if p["is_active"] else " - deactivated"): p
        for p in products
    }

    product = options[st.selectbox("Select Product", list(options))]

    with st.form(f"edit_product_form_{product['id']}"):
        name = st.text_input("Product Name", value=product["name"])
        description = st.text_area(
            "Description", value=product.get("description") or ""
        )

        category_id = _category_select(
            "Category",
            categories,
            names,
            current=product.get("category_id"),
            key=f"edit_category_{product['id']}"
        )

        col1, col2 = st.columns(2)
        with col1:
            purchase_price = st.number_input(
                "Purchase Price (€)", min_value=0.0, step=0.10,
                format="%.2f", value=float(product["purchase_price"])
            )
        with col2:
            selling_price = st.number_input(
                "Selling Price (€)", min_value=0.0, step=0.10,
                format="%.2f", value=float(product["selling_price"])
            )

        col3, col4 = st.columns(2)
        with col3:
            stock_quantity = st.number_input(
                "Stock Quantity", min_value=0, max_value=MAX_STOCK,
                step=1, value=int(product["stock_quantity"])
            )
        with col4:
            low_stock_threshold = st.number_input(
                "Low Stock Threshold", min_value=0, max_value=MAX_STOCK,
                step=1, value=int(product["low_stock_threshold"])
            )

        saved = st.form_submit_button("Save Changes")

    if saved:
        if not name.strip():
            st.error("Product name is required.")
            return

        try:
            api.update_product(product["id"], {
                "name": name.strip(),
                "description": description.strip() or None,
                "category_id": category_id,
                "purchase_price": price_payload(purchase_price),
                "selling_price": price_payload(selling_price),
                "stock_quantity": int(stock_quantity),
                "low_stock_threshold": int(low_stock_threshold)
            })
        except api.ApiError as error:
            st.error(f"Could not update product: {error.message}")
            return

        set_flash(f"Product '{name.strip()}' updated successfully.")
        st.rerun()

    st.divider()

    if product["is_active"]:
        st.subheader("Deactivate Product")
        st.caption("Past sales are kept. The product disappears from the sale form.")

        confirm = st.checkbox(
            "I confirm that I want to deactivate this product",
            key=f"confirm_deactivate_{product['id']}"
        )

        if st.button(
            "Deactivate Product",
            disabled=not confirm,
            key=f"deactivate_{product['id']}"
        ):
            try:
                api.delete_product(product["id"])
            except api.ApiError as error:
                st.error(f"Could not deactivate product: {error.message}")
                return

            set_flash(f"Product '{product['name']}' deactivated.")
            st.rerun()
    else:
        st.subheader("Reactivate Product")

        if st.button(
            "Reactivate Product",
            type="primary",
            key=f"reactivate_{product['id']}"
        ):
            try:
                api.update_product(product["id"], {"is_active": True})
            except api.ApiError as error:
                st.error(f"Could not reactivate product: {error.message}")
                return

            set_flash(f"Product '{product['name']}' reactivated.")
            st.rerun()


def _manage_categories(categories):
    st.subheader("Add Category")

    with st.form("add_category_form", clear_on_submit=True):
        new_name = st.text_input("Category Name")
        added = st.form_submit_button("Add Category")

    if added:
        if not new_name.strip():
            st.error("Category name is required.")
        else:
            try:
                api.create_category(new_name.strip())
            except api.ApiError as error:
                st.error(f"Could not add category: {error.message}")
                return

            set_flash(f"Category '{new_name.strip()}' added.")
            st.rerun()

    if not categories:
        st.info("No categories yet.")
        return

    st.divider()
    st.subheader("Rename or Delete Category")

    options = {category["name"]: category for category in categories}
    category = options[st.selectbox("Select Category", list(options))]

    new_category_name = st.text_input(
        "New name",
        value=category["name"],
        key=f"rename_{category['id']}"
    )

    if st.button("Rename Category", key=f"rename_btn_{category['id']}"):
        if not new_category_name.strip():
            st.error("Category name is required.")
        else:
            try:
                api.rename_category(category["id"], new_category_name.strip())
            except api.ApiError as error:
                st.error(f"Could not rename category: {error.message}")
                return

            set_flash("Category renamed.")
            st.rerun()

    st.caption("A category that still has products cannot be deleted.")

    confirm_delete = st.checkbox(
        "I confirm that I want to delete this category",
        key=f"confirm_delete_cat_{category['id']}"
    )

    if st.button(
        "Delete Category",
        disabled=not confirm_delete,
        key=f"delete_btn_{category['id']}"
    ):
        try:
            api.delete_category(category["id"])
        except api.ApiError as error:
            st.error(f"Could not delete category: {error.message}")
            return

        set_flash(f"Category '{category['name']}' deleted.")
        st.rerun()