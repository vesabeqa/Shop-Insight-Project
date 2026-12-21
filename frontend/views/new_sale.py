import streamlit as st

import api_client as api
from ui_helpers import money


def render():
    st.title("New Sale")
    st.caption("Register a new customer sale.")

    st.divider()

    if "sale_cart" not in st.session_state:
        st.session_state["sale_cart"] = []

    if st.session_state.pop("sale_success", False):
        st.success("Sale registered successfully!")

    # Load available products
    try:
        products = api.get_all_products()
    except api.ApiError as error:
        st.error(error.message)
        return

    available_products = [
        product
        for product in products
        if product["stock_quantity"] > 0
    ]

    st.subheader("Add Products")

    if not available_products:
        st.warning("No products available in stock.")
    else:
        product_options = {
            f"{p['name']} (Stock: {p['stock_quantity']})": p
            for p in available_products
        }

        with st.form("add_sale_item_form"):
            selected_name = st.selectbox(
                "Select Product",
                list(product_options.keys())
            )

            selected_product = product_options[selected_name]

            quantity = st.number_input(
                "Quantity",
                min_value=1,
                max_value=int(selected_product["stock_quantity"]),
                value=1,
                step=1
            )

            st.write(
                "Unit Price:",
                money(selected_product["selling_price"])
            )

            add_clicked = st.form_submit_button(
                "Add to Cart"
            )

        if add_clicked:
            product_id = selected_product["id"]

            existing_item = next(
                (
                    item
                    for item in st.session_state["sale_cart"]
                    if item["product_id"] == product_id
                ),
                None
            )

            current_quantity = (
                existing_item["quantity"]
                if existing_item
                else 0
            )

            new_quantity = current_quantity + int(quantity)

            if new_quantity > selected_product["stock_quantity"]:
                st.error(
                    "Not enough stock available."
                )
            else:
                if existing_item:
                    existing_item["quantity"] = new_quantity
                else:
                    st.session_state["sale_cart"].append({
                        "product_id": product_id,
                        "name": selected_product["name"],
                        "quantity": int(quantity),
                        "unit_price": float(
                            selected_product["selling_price"]
                        )
                    })

                st.rerun()

    st.divider()
    st.subheader("Shopping Cart")

    cart = st.session_state["sale_cart"]

    if not cart:
        st.info("Your cart is empty.")
        return

    total = 0

    for index, item in enumerate(cart):
        subtotal = (
            item["quantity"] * item["unit_price"]
        )

        total += subtotal

        col1, col2, col3 = st.columns(
            [4, 2, 1],
            vertical_alignment="center"
        )

        with col1:
            st.write(
                f"**{item['name']}**"
            )
            st.caption(
                f"{item['quantity']} × "
                f"{money(item['unit_price'])}"
            )

        with col2:
            st.write(money(subtotal))

        with col3:
            if st.button(
                "Remove",
                key=f"remove_{index}"
            ):
                cart.pop(index)
                st.rerun()

    st.divider()

    st.subheader(
        f"Total Amount: {money(total)}"
    )

    col1, col2 = st.columns(2)

    with col1:
        if st.button(
            "Clear Cart",
            use_container_width=True
        ):
            st.session_state["sale_cart"] = []
            st.rerun()

    with col2:
        confirm_sale = st.button(
            "Complete Sale",
            type="primary",
            use_container_width=True
        )

    if confirm_sale:
        # Send only fields required by the sales API
        items = [
            {
                "product_id": item["product_id"],
                "quantity": item["quantity"]
            }
            for item in cart
        ]

        try:
            api.create_sale(items)

            st.session_state["sale_cart"] = []
            st.session_state["sale_success"] = True

            st.rerun()

        except api.ApiError as error:
            st.error(
                f"Could not complete sale: {error.message}"
            )