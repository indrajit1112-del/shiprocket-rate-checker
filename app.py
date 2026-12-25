"""XRIG Shiprocket Rate Checker (Streamlit).

Live courier rates from Shiprocket API with insurance estimate + GST.
Credentials come from Streamlit Secrets only:
    SHIPROCKET_EMAIL = "..."
    SHIPROCKET_PASSWORD = "..."
Never hardcode credentials in this file.
"""

import requests
import streamlit as st

API_BASE = "https://apiv2.shiprocket.in/v1/external"
GST_RATE = 0.18
INSURANCE_RATE = 0.006  # 0.6% midpoint of the 0.4-0.8% estimate range

st.set_page_config(page_title="XRIG Shiprocket Rate Checker", page_icon="📦")
st.title("📦 XRIG Shiprocket Rate Checker")
st.caption("Live courier rates with insurance estimate and GST. Pickup: Chandannagar.")


def get_token() -> str | None:
    """Log in to Shiprocket and cache the token in session state."""
    if st.session_state.get("sr_token"):
        return st.session_state["sr_token"]
    try:
        email = st.secrets["SHIPROCKET_EMAIL"]
        password = st.secrets["SHIPROCKET_PASSWORD"]
    except Exception:
        st.error(
            "Shiprocket credentials are not set. Add SHIPROCKET_EMAIL and "
            "SHIPROCKET_PASSWORD in Streamlit Secrets (App settings > Secrets)."
        )
        return None
    try:
        resp = requests.post(
            f"{API_BASE}/auth/login",
            json={"email": email, "password": password},
            timeout=30,
        )
        resp.raise_for_status()
        token = resp.json().get("token")
    except requests.RequestException as exc:
        st.error(f"Shiprocket login failed: {exc}")
        return None
    if not token:
        st.error("Shiprocket login failed: no token in response. Check credentials in Secrets.")
        return None
    st.session_state["sr_token"] = token
    return token


def fetch_rates(token, pickup, delivery, weight, cod, length, breadth, height):
    params = {
        "pickup_postcode": pickup,
        "delivery_postcode": delivery,
        "weight": weight,
        "cod": 1 if cod else 0,
        "length": length,
        "breadth": breadth,
        "height": height,
    }
    resp = requests.get(
        f"{API_BASE}/courier/serviceability/",
        params=params,
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
    )
    if resp.status_code == 401:
        # Token expired: clear cache and retry once with a fresh login.
        st.session_state.pop("sr_token", None)
        token = get_token()
        if not token:
            return None
        resp = requests.get(
            f"{API_BASE}/courier/serviceability/",
            params=params,
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        )
    resp.raise_for_status()
    return resp.json()


def money(value) -> str:
    return f"₹{value:,.2f}"


# --- Inputs ---
col1, col2 = st.columns(2)
with col1:
    pickup_pin = st.text_input("Pickup PIN code", value="712136", max_chars=6)
    delivery_pin = st.text_input("Delivery PIN code", value="", max_chars=6,
                                 placeholder="e.g. 110001")
    weight = st.number_input("Weight (kg)", min_value=0.1, value=20.0, step=0.5)
with col2:
    length = st.number_input("Box length (cm)", min_value=1, value=60)
    breadth = st.number_input("Box breadth (cm)", min_value=1, value=30)
    height = st.number_input("Box height (cm)", min_value=1, value=60)

payment = st.radio("Payment type", ["Prepaid", "COD"], horizontal=True)
cod = payment == "COD"

insurance = st.checkbox("Insurance shoho price dekhao (full invoice value cover)")
invoice_value = 0
if insurance:
    invoice_value = st.number_input(
        "Invoice value (₹)", min_value=0, value=100000, step=1000
    )
    st.caption(
        "Insurance premium is an estimate at 0.6% of invoice value "
        "(Shiprocket SR Secure range is roughly 0.4-0.8%). Actual premium "
        "is deducted from the Shiprocket wallet at order time. Cover is on "
        "full declared value; claim assessment excludes GST/shipping and "
        "may be capped at 80% above ₹27,000 as per Shiprocket terms."
    )

volumetric = (length * breadth * height) / 5000
chargeable = max(weight, volumetric)
st.caption(
    f"Volumetric weight: {volumetric:.1f} kg · Chargeable weight: {chargeable:.1f} kg"
)

if st.button("Check rates", type="primary"):
    if not (pickup_pin.isdigit() and len(pickup_pin) == 6):
        st.error("Pickup PIN code must be 6 digits.")
        st.stop()
    if not (delivery_pin.isdigit() and len(delivery_pin) == 6):
        st.error("Delivery PIN code must be 6 digits.")
        st.stop()

    token = get_token()
    if not token:
        st.stop()

    with st.spinner("Shiprocket theke live rate anchhi..."):
        try:
            data = fetch_rates(
                token, pickup_pin, delivery_pin, weight, cod,
                length, breadth, height,
            )
        except requests.RequestException as exc:
            st.error(f"Rate check failed: {exc}")
            st.stop()

    couriers = []
    try:
        couriers = data["data"]["available_courier_companies"]
    except (TypeError, KeyError):
        pass
    if not couriers:
        st.warning("No courier available for this PIN code / weight combination.")
        st.stop()

    premium = invoice_value * INSURANCE_RATE if insurance else 0

    rows = []
    for c in couriers:
        rate = float(c.get("rate") or 0)
        subtotal = rate + premium
        gst = subtotal * GST_RATE
        rows.append(
            {
                "Courier": c.get("courier_name", "-"),
                "Shipping": rate,
                "Insurance": premium,
                "GST 18%": gst,
                "Final with GST": subtotal + gst,
                "EDD": c.get("etd") or c.get("estimated_delivery_days") or "-",
                "COD": "Yes" if c.get("cod") else "No",
                "_days": c.get("estimated_delivery_days") or 999,
            }
        )

    rows.sort(key=lambda r: r["Final with GST"])
    cheapest = rows[0]
    fastest = min(rows, key=lambda r: r["_days"])

    st.subheader("Summary")
    s1, s2 = st.columns(2)
    with s1:
        st.metric(
            f"Cheapest: {cheapest['Courier']}",
            money(cheapest["Final with GST"]),
            help="Final with GST",
        )
    with s2:
        st.metric(
            f"Fastest: {fastest['Courier']}",
            money(fastest["Final with GST"]),
            help=f"EDD: {fastest['EDD']}",
        )
    if insurance:
        st.caption(
            f"Insurance premium estimate: {money(premium)} "
            f"(0.6% of {money(invoice_value)}; range 0.4-0.8% = "
            f"{money(invoice_value * 0.004)} to {money(invoice_value * 0.008)})"
        )

    st.subheader(f"All couriers ({len(rows)})")
    display = [
        {
            "Courier": r["Courier"],
            "Shipping (GST chara)": money(r["Shipping"]),
            "Insurance": money(r["Insurance"]) if insurance else "-",
            "GST 18%": money(r["GST 18%"]),
            "Final with GST": money(r["Final with GST"]),
            "EDD": r["EDD"],
            "COD": r["COD"],
        }
        for r in rows
    ]
    st.dataframe(display, use_container_width=True, hide_index=True)
    st.caption(
        "Shipping rate is the Shiprocket API rate without GST. "
        "Final with GST adds 18% GST on shipping"
        + (" + insurance." if insurance else ".")
    )
