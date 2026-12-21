import streamlit as st
import pandas as pd

import api_client as api
from ui_helpers import money


def render():
    user = api.current_user()
    is_owner = str(user.get("role", "")).lower() == "owner"

    st.title("Products")
    st.caption("Manage and view your business products.")

    st.divider()

    # Categories
    try:
        categories = api.get_categories()
    except Exception as e:
        st.error(f"Could not load categories: {e}")
        return

    category_options = {
        category["name"]: category["id"]
        for category in categories
    }

    category_names = list(category_options.keys())

    # Filters
    st.subheader("Product List")

    col1, col2 = st.columns(2)

    with col1:
        search = st.text_input(
            "Search Products",
            placeholder="Search by product name"
        )

    with col2:
        selected_category = st.selectbox(
            "Filter by Category",
            ["All Categories"] + category_names
        )

    category_id = category_options.get(selected_category)

    if st.button("Refresh Products"):
        st.rerun()

    # Load products
    try:
        products = api.get_all_products(
            search=search or None,
            category_id=category_id
        )
    except Exception as e:
        st.error(f"Could not load products: {e}")
        return

    if products:
        rows = []

        for product in products:
            rows.append({
                "ID": product["id"],
                "Product": product["name"],
                "Category": next(
                    (
                        name
                        for name, cid in category_options.items()
                        if cid == product.get("category_id")
                    ),
                    "Unknown"
                ),
                "Purchase Price": money(
                    product["purchase_price"]
                ),
                "Selling Price": money(
                    product["selling_price"]
                ),
                "Stock": product["stock_quantity"],
                "Low Stock Threshold": product[
                    "low_stock_threshold"
                ]
            })

        df = pd.DataFrame(rows)

        st.dataframe(
            df,
            use_container_width=True,
            hide_index=True
        )

        st.caption(f"Total products: {len(products)}")

    else:
        st.info("No products found.")

    # Only Owner can manage products
    if not is_owner:
        return

    st.divider()

    # Add product
    st.subheader("Add New Product")

    if not category_names:
        st.warning(
            "Create a category before adding products."
        )
    else:
        with st.form("add_product_form"):
            name = st.text_input("Product Name")

            description = st.text_area("Description")

            category_name = st.selectbox(
                "Product Category",
                category_names
            )

            purchase_price = st.number_input(
                "Purchase Price (€)",
                min_value=0.0,
                step=0.5
            )

            selling_price = st.number_input(
                "Selling Price (€)",
                min_value=0.0,
                step=0.5
            )

            stock_quantity = st.number_input(
                "Stock Quantity",
                min_value=0,
                step=1
            )

            low_stock_threshold = st.number_input(
                "Low Stock Threshold",
                min_value=0,
                step=1
            )

            submitted = st.form_submit_button(
                "Add Product"
            )

            if submitted:
                if not name.strip():
                    st.error("Product name is required.")
                else:
                    payload = {
                        "name": name.strip(),
                        "description": description,
                        "category_id": category_options[
                            category_name
                        ],
                        "purchase_price": purchase_price,
                        "selling_price": selling_price,
                        "stock_quantity": int(
                            stock_quantity
                        ),
                        "low_stock_threshold": int(
                            low_stock_threshold
                        )
                    }

                    try:
                        api.create_product(payload)
                        st.success(
                            "Product added successfully!"
                        )
                    except Exception as e:
                        st.error(
                            f"Could not add product: {e}"
                        )

    # Edit product
    st.divider()
    st.subheader("Edit Product")

    if products:
        product_options = {
            f"{p['name']} (ID: {p['id']})": p
            for p in products
        }

        selected_product = st.selectbox(
            "Select Product",
            list(product_options.keys())
        )

        product = product_options[selected_product]

        with st.form(
            f"edit_product_form_{product['id']}"
        ):
            edit_name = st.text_input(
                "Product Name",
                value=product["name"]
            )

            edit_description = st.text_area(
                "Description",
                value=product.get("description") or ""
            )

            current_category = product.get(
                "category_id"
            )

            category_ids = list(
                category_options.values()
            )

            category_index = (
                category_ids.index(current_category)
                if current_category in category_ids
                else 0
            )

            if category_names:
                edit_category = st.selectbox(
                    "Category",
                    category_names,
                    index=category_index
                )
            else:
                edit_category = None

            edit_purchase = st.number_input(
                "Purchase Price (€)",
                min_value=0.0,
                value=float(product["purchase_price"]),
                step=0.5
            )

            edit_selling = st.number_input(
                "Selling Price (€)",
                min_value=0.0,
                value=float(product["selling_price"]),
                step=0.5
            )

            edit_stock = st.number_input(
                "Stock Quantity",
                min_value=0,
                value=int(product["stock_quantity"]),
                step=1
            )

            edit_threshold = st.number_input(
                "Low Stock Threshold",
                min_value=0,
                value=int(product["low_stock_threshold"]),
                step=1
            )

            save_changes = st.form_submit_button(
                "Save Changes"
            )

            if save_changes:
                if not edit_name.strip():
                    st.error("Product name is required.")
                else:
                    payload = {
                        "name": edit_name.strip(),
                        "description": edit_description,
                        "purchase_price": edit_purchase,
                        "selling_price": edit_selling,
                        "stock_quantity": int(edit_stock),
                        "low_stock_threshold": int(
                            edit_threshold
                        )
                    }

                    if edit_category is not None:
                        payload["category_id"] = (
                            category_options[edit_category]
                        )

                    try:
                        api.update_product(
                            product["id"],
                            payload
                        )
                        st.success(
                            "Product updated successfully!"
                        )
                    except Exception as e:
                        st.error(
                            f"Could not update product: {e}"
                        )

    # Delete product
    st.divider()
    st.subheader("Deactivate Product")

    if products:
        delete_options = {
            f"{p['name']} (ID: {p['id']})": p["id"]
            for p in products
        }

        selected_delete = st.selectbox(
            "Select Product to Deactivate",
            list(delete_options.keys())
        )

        confirm_delete = st.checkbox(
            "I confirm that I want to deactivate this product"
        )

        if st.button(
            "Deactivate Product",
            disabled=not confirm_delete
        ):
            product_id = delete_options[
                selected_delete
            ]

            try:
                api.delete_product(product_id)
                st.success(
                    "Product deactivated successfully!"
                )
                st.rerun()
            except Exception as e:
                st.error(
                    f"Could not deactivate product: {e}"
                )
