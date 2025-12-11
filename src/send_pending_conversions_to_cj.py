# src/send_pending_conversions_to_cj.py
"""
Daily CJ Sender
---------------
- Reads unsent rows from Supabase (cj_conversions)
- For each Sirix transaction, fetches lv_AdditionalInfo from SQL
  to derive discount & coupon
- Builds CJ "newOrders" payloads
- Sends to CJ via live GraphQL endpoint
- Marks rows as sent in Supabase (sent_to_cj, sent_at, cj_response_*)
"""

import json
from datetime import datetime, timezone
from typing import List, Dict, Any

import pandas as pd
import requests

from .config import (
    SUPABASE_URL,
    SUPABASE_SERVICE_KEY,
    CJ_ENTERPRISE_ID,
    CJ_ACTION_ID,
)
from .db_loader import make_engine
from .supabase_client import _supabase_headers
from .mapper import parse_additional_info
from .cj_client import send_orders_to_cj


BATCH_LIMIT = 1000  # max rows per daily run
TEST_ONLY_SUPABASE_UPDATE = False  # set to False in LIVE production


# -----------------------------
# Helpers
# -----------------------------
def to_utc_iso(dt_val) -> str:
    """
    Convert datetime (string or pandas Timestamp) to ISO-8601 UTC string with Z.
    """
    if isinstance(dt_val, str):
        dt_val = pd.to_datetime(dt_val)

    if isinstance(dt_val, pd.Timestamp):
        dt_val = dt_val.to_pydatetime()

    if not isinstance(dt_val, datetime):
        raise ValueError(f"Unsupported datetime type: {type(dt_val)}")

    if dt_val.tzinfo is None:
        dt_val = dt_val.replace(tzinfo=timezone.utc)
    else:
        dt_val = dt_val.astimezone(timezone.utc)

    return dt_val.isoformat().replace("+00:00", "Z")


def normalize_currency(curr: Any) -> str:
    """
    Map CRM currency labels to CJ codes.
    For now:
      - 'US Dollar' -> 'USD'
      - 'USD'       -> 'USD'
    """
    if curr is None or (isinstance(curr, float) and pd.isna(curr)):
        return "USD"

    s = str(curr).strip()
    mapping = {
        "US Dollar": "USD",
        "USD": "USD",
    }
    return mapping.get(s, s or "USD")


# -----------------------------
# Supabase: fetch pending conversions
# -----------------------------
def fetch_pending_conversions(limit: int = BATCH_LIMIT) -> List[Dict[str, Any]]:
    """
    Pull unsent rows from public.cj_conversions:
      sent_to_cj = false
    """
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        raise RuntimeError("Supabase URL / SERVICE_KEY not configured in .env")

    url = f"{SUPABASE_URL}/rest/v1/cj_conversions"
    headers = _supabase_headers()

    params = {
        "sent_to_cj": "eq.false",
        "order": "deposit_time.asc",
        "limit": str(limit),
        "select": ",".join(
            [
                "id",
                "sirix_transaction_id",
                "cj_event",
                "amount",
                "currency",
                "customer_status",
                "deposit_time",
                "cj_data",
            ]
        ),
    }

    print("[SUPABASE] Fetching pending conversions...")
    resp = requests.get(url, headers=headers, params=params, timeout=30)

    if resp.status_code != 200:
        raise RuntimeError(f"Supabase fetch failed ({resp.status_code}): {resp.text}")

    data = resp.json()
    if not isinstance(data, list):
        raise RuntimeError(f"Unexpected Supabase payload: {data}")

    print(f"[SUPABASE] Pending conversions fetched: {len(data)}")
    return data


# -----------------------------
# SQL: fetch lv_AdditionalInfo for tx IDs
# -----------------------------
def fetch_additional_info_for_transactions(
    tx_ids: List[str],
) -> Dict[str, Dict[str, Any]]:
    """
    Given a list of Lv_monetarytransactionId values, pull lv_AdditionalInfo
    from dbo.Lv_monetarytransaction and parse discount/coupon.
    Returns:
      { tx_id: {"discount": float, "coupon": str}, ... }
    """
    if not tx_ids:
        return {}

    engine = make_engine()
    # Build IN clause
    unique_ids = sorted(set(tx_ids))
    placeholders = ",".join(f"'{tid}'" for tid in unique_ids)

    query = f"""
    SELECT
        Lv_monetarytransactionId,
        lv_AdditionalInfo
    FROM dbo.Lv_monetarytransaction
    WHERE Lv_monetarytransactionId IN ({placeholders});
    """

    print("[DB] Fetching lv_AdditionalInfo for CJ batch...")
    df = pd.read_sql(query, engine)
    print(f"[DB] Loaded {len(df)} rows with lv_AdditionalInfo")

    result: Dict[str, Dict[str, Any]] = {}

    for _, row in df.iterrows():
        tx_id = str(row["Lv_monetarytransactionId"])
        discount, coupon = parse_additional_info(row.get("lv_AdditionalInfo"), tx_id)
        result[tx_id] = {
            "discount": float(discount or 0.0),
            "coupon": coupon or "",
        }

    return result


# -----------------------------
# Build CJ orders
# -----------------------------
def build_cj_orders(
    conversions: List[Dict[str, Any]],
    tx_extra: Dict[str, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Build the list of CJ "newOrders" payloads from:
      - Supabase conversions (base info)
      - SQL extra data (discount, coupon)
    """
    orders: List[Dict[str, Any]] = []

    for conv in conversions:
        tx_id = conv["sirix_transaction_id"]
        cj_event = conv["cj_event"]
        amount = float(conv["amount"])
        deposit_time = conv["deposit_time"]
        customer_status = conv.get("customer_status") or "New"
        currency = normalize_currency(conv.get("currency"))

        extra = tx_extra.get(tx_id, {})
        # discount = float(extra.get("discount", 0.0))  >> no longer used for cj
        # coupon = extra.get("coupon") or ""

        event_time_iso = to_utc_iso(deposit_time)

        order: Dict[str, Any] = {
            "enterpriseId": int(CJ_ENTERPRISE_ID),
            "actionTrackerId": int(CJ_ACTION_ID),
            "eventTime": event_time_iso,
            "orderId": tx_id,
            "cjEvent": cj_event,
            "amount": amount,
            "currency": currency,
            "verticalParameters": {
                "customerStatus": customer_status,
            },
        }

        # if coupon:
        #     order["coupon"] = coupon

        orders.append(order)

    print(f"[CJ] Built {len(orders)} CJ orders.")
    return orders


# -----------------------------
# Supabase: mark conversions as sent / error
# -----------------------------
def update_conversions_status(
    conversions: List[Dict[str, Any]],
    status: str,
    response_obj: Any,
    mark_sent: bool,
) -> None:
    """
    Update cj_conversions rows (by id) with:
      - sent_to_cj
      - sent_at
      - cj_response_status
      - cj_response_raw

    IMPORTANT: we use PATCH with a filter on id, not an upsert,
    so we don't hit NOT NULL constraints or create new rows.
    """
    if not conversions:
        return

    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        raise RuntimeError("Supabase URL / SERVICE_KEY not configured in .env")

    now_utc = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    headers = _supabase_headers()

    for conv in conversions:
        row_id = conv["id"]

        payload = {
            "sent_to_cj": bool(mark_sent),
            "sent_at": now_utc,
            "cj_response_status": status,
            "cj_response_raw": response_obj,
        }

        url = f"{SUPABASE_URL}/rest/v1/cj_conversions?id=eq.{row_id}"

        print(f"[SUPABASE] Updating cj_conversions id={row_id} with status='{status}' ...")
        resp = requests.patch(url, headers=headers, data=json.dumps(payload), timeout=30)

        if not resp.ok:
            print("[ERROR] Failed to update cj_conversions row:")
            print("Status:", resp.status_code)
            print("Body:", resp.text[:500])
        else:
            print("[SUPABASE] Row update successful.")

def refresh_cj_summary():
    """
    Call the Supabase RPC function refresh_cj_summary()
    to refresh the materialized view public.cj_conversions_summary.
    """
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        print("[SUMMARY] Supabase config missing; cannot refresh summary.")
        return

    url = f"{SUPABASE_URL}/rest/v1/rpc/refresh_cj_summary"
    headers = _supabase_headers()

    print("[SUMMARY] Refreshing cj_conversions_summary materialized view...")
    resp = requests.post(url, headers=headers, json={})

    if not resp.ok:
        print("[SUMMARY] Failed to refresh summary:")
        print("Status:", resp.status_code)
        print("Body:", resp.text[:300])
    else:
        print("[SUMMARY] Summary refresh OK.")


# -----------------------------
# Main
# -----------------------------
def main():
    # 1) Fetch pending conversions
    conversions = fetch_pending_conversions(limit=BATCH_LIMIT)
    if not conversions:
        print("[INFO] No pending conversions to send.")
        return

    # 2) Fetch additional info (discount + coupon) from SQL
    tx_ids = [c["sirix_transaction_id"] for c in conversions]
    tx_extra = fetch_additional_info_for_transactions(tx_ids)

    # 3) Build CJ orders
    orders = build_cj_orders(conversions, tx_extra)
    if not orders:
        print("[INFO] No valid orders to send to CJ.")
        return

    if TEST_ONLY_SUPABASE_UPDATE:
        # TEST MODE: do NOT call CJ, just mark as sent in Supabase
        print("[TEST] Skipping CJ call, only updating Supabase status...")
        fake_response = {"note": "test update only, no CJ call"}
        update_conversions_status(
            conversions,
            status="success",
            response_obj=fake_response,
            mark_sent=True,
        )
        # Refresh summary after status updates
        refresh_cj_summary()
        print("[TEST] Done. Row(s) should now have sent_to_cj = true.")
        return

    # 4) REAL MODE: Call CJ live API
    try:
        print(f"[CJ] Sending {len(orders)} orders to CJ LIVE endpoint...")
        cj_response = send_orders_to_cj(orders)
        print("[CJ] CJ response:")
        print(json.dumps(cj_response, indent=2))

        # Mark as SENT
        update_conversions_status(
            conversions,
            status="success",
            response_obj=cj_response,
            mark_sent=True,
        )

        # Refresh summary after successful send
        refresh_cj_summary()

    except Exception as e:
        err_msg = f"error: {e}"
        print(f"[ERROR] Failed to send orders to CJ: {e}")

        # Mark as error but keep sent_to_cj = false (so we can retry tomorrow)
        update_conversions_status(
            conversions,
            status=err_msg,
            response_obj={"error": str(e)},
            mark_sent=False,
        )


if __name__ == "__main__":
    main()
