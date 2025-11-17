# src/mapper.py
import json
from datetime import datetime, timezone
from typing import Any, Dict

import pandas as pd

from .config import (
    CJ_ENTERPRISE_ID,
    CJ_ACTION_ID,
    COL_TX_ID,
    COL_CREATED_ON,
    COL_AMOUNT,
    COL_NET_USD,
    COL_APPROVED,
    COL_ACCOUNT_ID,
    COL_ADDITIONAL_INFO,
    COL_CURRENCY,
    COL_CJEVENT,
    COL_EMAIL,
)
from .supabase_client import get_latest_valid_cjevent_for_email


def to_iso8601_utc(value: Any) -> str:
    if pd.isna(value):
        raise ValueError("Missing CreatedOn for transaction")
    dt = value
    if not isinstance(dt, datetime):
        dt = pd.to_datetime(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat().replace("+00:00", "Z")


def is_funded_account_transaction(row: pd.Series) -> bool:
    """
    Placeholder for funded-account logic.

    Currently: treat any approved transaction as eligible.
    You should tighten this with a transaction type column if available.
    """
    approved = row.get(COL_APPROVED)
    return bool(approved)


def derive_customer_status(row: pd.Series, df_all: pd.DataFrame) -> str:
    """
    "New" if this is the first approved transaction for that account,
    otherwise "Return".
    """
    account_id = row.get(COL_ACCOUNT_ID)
    if not account_id:
        return "New"

    acc_rows = df_all[df_all[COL_ACCOUNT_ID] == account_id]
    acc_rows = acc_rows[acc_rows[COL_APPROVED] == True]  # noqa: E712

    if acc_rows.empty:
        return "New"

    acc_rows = acc_rows.sort_values(by=COL_CREATED_ON)
    first_tx_id = acc_rows.iloc[0][COL_TX_ID]

    return "New" if first_tx_id == row[COL_TX_ID] else "Return"


# in src/mapper.py

def parse_additional_info(additional_info: Any, tx_id: Any) -> tuple[float, str]:
    """
    Parse lv_AdditionalInfo JSON and extract:
      - orderDiscountAmount -> discount (float)
      - orderDiscountCode   -> coupon (str)

    JSON example:
    {
      "name": "25 USD",
      "orderDiscountCode": "Insta15",
      "orderDiscountAmount": 15,
      ...
    }
    """
    if pd.isna(additional_info) or additional_info is None:
        return 0.0, ""

    if isinstance(additional_info, dict):
        data = additional_info
    else:
        try:
            data = json.loads(str(additional_info))
        except json.JSONDecodeError:
            print(f"[WARN] Could not parse lv_AdditionalInfo JSON for tx {tx_id}")
            return 0.0, ""

    raw_discount = data.get("orderDiscountAmount")
    try:
        discount = float(raw_discount) if raw_discount is not None else 0.0
    except (TypeError, ValueError):
        discount = 0.0

    coupon = data.get("orderDiscountCode") or ""
    coupon = str(coupon).strip() if coupon is not None else ""

    return discount, coupon


def resolve_cjevent(row: pd.Series) -> str:
    """
    Resolve cjEvent for this transaction.

    Priority:
    1) If CRM already has a cjEvent column populated (lv_cjevent) – use it.
    2) Otherwise, query Supabase cj_clicks using the account email.
    """
    # 1) From CRM column (if exists & populated)
    cjevent_crm = row.get(COL_CJEVENT)
    if cjevent_crm and not pd.isna(cjevent_crm):
        return str(cjevent_crm)

    # 2) From Supabase, using email + CreatedOn
    email = row.get(COL_EMAIL)
    created_on = row.get(COL_CREATED_ON)

    if pd.isna(email) or not email:
        raise ValueError("No email available to fetch cjEvent from Supabase")

    if not isinstance(created_on, datetime):
        created_on = pd.to_datetime(created_on)

    cj_event = get_latest_valid_cjevent_for_email(str(email), created_on)
    if not cj_event:
        raise ValueError(f"No valid cjEvent found in Supabase for email {email}")

    return str(cj_event)


def build_cj_order(row: pd.Series, df_all: pd.DataFrame) -> Dict[str, Any]:
    """
    Build a CJ 'new order' dict from a single Lv_monetarytransaction row,
    aligned with your mapping table:

    enterpriseId                 1594199 (constant)
    actionTrackerId              504472 (constant)
    eventTime                    CreatedOn (ISO-8601 UTC)
    orderId                      Lv_monetarytransactionId
    cjEvent                      Supabase/CRM
    amount                       Lv_Amount
    discount                     orderDiscountAmount (from lv_AdditionalInfo JSON)
    coupon                     orderDiscountCode (from lv_AdditionalInfo JSON)
    currency                     TransactionCurrencyIdName
    verticalParameters.customerStatus  derived "New"/"Return"
    """
    tx_id = row[COL_TX_ID]
    order_id = str(tx_id)
    event_time = to_iso8601_utc(row[COL_CREATED_ON])

    # Amount (Lv_Amount primary, NetDepositUSD fallback)
    amount = row.get(COL_AMOUNT)
    if pd.isna(amount):
        amount = row.get(COL_NET_USD)
    if pd.isna(amount):
        raise ValueError(f"Missing amount for transaction {order_id}")

    # Currency
    currency = row.get(COL_CURRENCY)
    if not currency or pd.isna(currency):
        raise ValueError(f"Missing currency for transaction {order_id}")
    currency = str(currency)

    # Discount + coupon from lv_AdditionalInfo JSON
    discount, coupon = parse_additional_info(row.get(COL_ADDITIONAL_INFO), tx_id)

    # cjEvent: from CRM or Supabase
    cj_event = resolve_cjevent(row)

    # CustomerStatus: New / Return
    customer_status = derive_customer_status(row, df_all)

    order: Dict[str, Any] = {
        "enterpriseId": int(CJ_ENTERPRISE_ID),
        "actionTrackerId": int(CJ_ACTION_ID),
        "eventTime": event_time,
        "orderId": order_id,
        "cjEvent": cj_event,
        "amount": float(amount),
        "discount": float(discount),
        "currency": currency,
        "verticalParameters": {
            "customerStatus": customer_status
        },
    }

    # Only include coupon if present (CJ is fine with it being omitted)
    if coupon:
        order["coupon"] = coupon

    return order
