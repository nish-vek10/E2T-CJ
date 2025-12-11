# src/sync_crm_to_supabase_conversions.py

import json
from datetime import datetime, timezone
from typing import List, Dict, Any

import pandas as pd
import requests

from .db_loader import make_engine
from .config import SUPABASE_URL, SUPABASE_SERVICE_KEY, LV_MONETARY_TABLE, CJ_REQUIRED_CJDATA


def fetch_cj_eligible_transactions() -> pd.DataFrame:
    """
    Pull approved deposit transactions from Lv_monetarytransaction
    joined with Account, where the Account has Lv_Tag (CJ cjevent)
    populated.
    """
    engine = make_engine()

    # extra filter by specific cjdata / Lv_Tag1 value
    cjdata_filter = ""
    if CJ_REQUIRED_CJDATA:
        cjdata_filter = f" AND a.Lv_Tag1 = '{CJ_REQUIRED_CJDATA}'"

    query = f"""
    SELECT
        mt.Lv_monetarytransactionId      AS sirix_transaction_id,
        mt.lv_accountid                  AS sirix_account_id,
        mt.lv_tpaccountidName            AS sirix_tpaccount_id,
        mt.CreatedOn                     AS deposit_time,
        mt.Lv_Amount                     AS amount,
        mt.TransactionCurrencyIdName     AS currency,
        mt.Lv_FirstTimeDeposit           AS is_first_time_deposit,
        mt.lv_AdditionalInfo             AS additional_info,

        a.AccountId                      AS account_id_raw,
        a.Name                           AS client_name,
        a.EMailAddress1                  AS client_email,
        a.Lv_Tag                         AS cj_event,
        a.Lv_Tag1                        AS cj_data
    FROM {LV_MONETARY_TABLE} AS mt
    JOIN dbo.Account AS a
      ON mt.lv_accountid = a.AccountId
    WHERE
        mt.Lv_TransactionApproved = 1
        AND a.Lv_Tag IS NOT NULL
        AND a.Lv_Tag <> ''
        {cjdata_filter}
    ORDER BY
        mt.CreatedOn DESC;
    """

    print("[DB] Running CJ-eligible query (Lv_monetarytransaction + Account)...")
    df = pd.read_sql(query, engine)
    print(f"[DB] Loaded {len(df)} CJ-eligible rows")
    return df


def to_utc_iso(dt_val) -> str:
    """
    Convert datetime from SQL/pandas to ISO-8601 UTC string.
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


def map_customer_status(is_first_time_deposit: Any) -> str:
    """
    Map Lv_FirstTimeDeposit to 'New' / 'Return'.

    - TRUE / 1  -> 'New'
    - FALSE / 0 -> 'Return'
    - NULL      -> default to 'New' (defensive, but this shouldn't normally happen)
    """
    if pd.isna(is_first_time_deposit):
        return "New"

    # pandas usually gives bool for bit columns
    if isinstance(is_first_time_deposit, bool):
        return "New" if is_first_time_deposit else "Return"

    # fallback for weird types (0/1, 'True'/'False', etc.)
    try:
        return "New" if bool(is_first_time_deposit) else "Return"
    except Exception:
        return "New"


def parse_plan_fields(additional_info: Any, tx_id: Any) -> Dict[str, Any]:
    """
    Extract plan-related fields from lv_AdditionalInfo JSON:
      - plan_amount  (basicDepositAmount)
      - discount     (orderDiscountAmount)
      - coupon       (orderDiscountCode)
      - plan_name    (name)
    """
    plan_amount = None
    discount = None
    coupon = ""
    plan_name = None

    if pd.isna(additional_info) or additional_info is None:
        return {
            "plan_amount": plan_amount,
            "discount": discount,
            "coupon": coupon,
            "plan_name": plan_name,
        }

    try:
        data = json.loads(str(additional_info))
    except json.JSONDecodeError:
        print(f"[WARN] Could not parse lv_AdditionalInfo JSON for tx {tx_id}")
        return {
            "plan_amount": plan_amount,
            "discount": discount,
            "coupon": coupon,
            "plan_name": plan_name,
        }

    # basicDepositAmount -> plan_amount (plan price before discount)
    raw_plan = data.get("basicDepositAmount")
    try:
        plan_amount = float(raw_plan) if raw_plan is not None else None
    except (TypeError, ValueError):
        plan_amount = None

    # orderDiscountAmount -> discount
    raw_disc = data.get("orderDiscountAmount")
    try:
        discount = float(raw_disc) if raw_disc is not None else None
    except (TypeError, ValueError):
        discount = None

    # orderDiscountCode -> coupon
    raw_coupon = data.get("orderDiscountCode")
    coupon = str(raw_coupon).strip() if raw_coupon is not None else ""

    # name -> plan_name (e.g. "$1k Funded")
    plan_name = data.get("name")

    return {
        "plan_amount": plan_amount,
        "discount": discount,
        "coupon": coupon,
        "plan_name": plan_name,
    }


def build_supabase_payload(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Transform the joined DataFrame into a list of dicts
    suitable for upserting into public.cj_conversions.
    """
    records: List[Dict[str, Any]] = []

    for _, row in df.iterrows():
        try:
            deposit_time = row["deposit_time"]
            deposit_iso = to_utc_iso(deposit_time)

            amount = row.get("amount")
            if pd.isna(amount):
                raise ValueError("Missing amount")

            currency = row.get("currency") or "USD"

            cj_event = row.get("cj_event")
            if not cj_event or pd.isna(cj_event):
                print(f"[WARN] Row without cj_event, skipping tx {row.get('sirix_transaction_id')}")
                continue

            customer_status = map_customer_status(row.get("is_first_time_deposit"))

            # parse plan fields from lv_AdditionalInfo JSON
            plan_fields = parse_plan_fields(
                row.get("additional_info"),
                row.get("sirix_transaction_id"),
            )

            item: Dict[str, Any] = {
                "sirix_transaction_id": str(row["sirix_transaction_id"]),
                "sirix_account_id":     str(row["sirix_account_id"]),
                "sirix_tpaccount_id":   str(row.get("sirix_tpaccount_id"))
                    if not pd.isna(row.get("sirix_tpaccount_id")) else None,

                "client_name":          row.get("client_name"),
                "client_email":         row.get("client_email"),
                "cj_event":             str(cj_event),
                "cj_data":              row.get("cj_data"),
                "customer_status":      customer_status,

                # existing: final amount paid (Lv_Amount / finalDepositAmount)
                "amount":               float(amount),
                "currency":             str(currency),
                "deposit_time":         deposit_iso,

                # NEW: internal tracking fields from lv_AdditionalInfo
                "plan_amount":          plan_fields["plan_amount"],   # basicDepositAmount
                "discount":             plan_fields["discount"],      # orderDiscountAmount
                "coupon":               plan_fields["coupon"],        # orderDiscountCode
                "plan_name":            plan_fields["plan_name"],     # name ("$1k Funded")
            }
            records.append(item)
        except Exception as e:
            print(f"[WARN] Skipping row due to error: {e}")

    print(f"[INFO] Prepared {len(records)} records for Supabase upsert.")
    return records


def upsert_to_supabase_conversions(records: List[Dict[str, Any]]) -> None:
    """
    Upsert the list of conversion candidates into public.cj_conversions
    using Supabase REST API and the service role key.
    """
    if not records:
        print("[INFO] No records to upsert to Supabase.")
        return

    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        raise RuntimeError("Supabase URL / SERVICE_KEY not configured in .env")

    url = f"{SUPABASE_URL}/rest/v1/cj_conversions?on_conflict=sirix_transaction_id"

    headers = {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
        # Use the unique(sirix_transaction_id) constraint to ignore duplicates
        "Prefer": "resolution=ignore-duplicates",
    }

    print(f"[SUPABASE] Upserting {len(records)} rows into cj_conversions ...")
    resp = requests.post(url, headers=headers, data=json.dumps(records), timeout=60)

    if not resp.ok:
        print("[ERROR] Supabase upsert failed:")
        print("Status:", resp.status_code)
        print("Body:", resp.text[:500])
        return

    print("[SUPABASE] Upsert successful.")


def main():
    df = fetch_cj_eligible_transactions()
    records = build_supabase_payload(df)
    upsert_to_supabase_conversions(records)


if __name__ == "__main__":
    main()
