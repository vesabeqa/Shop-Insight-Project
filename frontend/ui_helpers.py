
from decimal import Decimal, InvalidOperation

import streamlit as st


CURRENCY = "€"


def to_decimal(value) -> Decimal:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def money(value) -> str:
    return f"{CURRENCY}{to_decimal(value):,.2f}"


def price_payload(value: float) -> str:
    return f"{value:.2f}"


def set_flash(message: str) -> None:
    st.session_state["flash"] = message


def show_flash() -> None:
    message = st.session_state.pop("flash", None)
    if message:
        st.success(message)
