# src/sync_monetary_to_cj.py
import json

from .db_loader import load_monetary_transactions
from .mapper import is_funded_account_transaction, build_cj_order
from .cj_client import send_orders_to_cj


def main():
    df = load_monetary_transactions()  # entire table or slice

    eligible_rows = df[df["Lv_TransactionApproved"] == True]  # noqa: E712

    new_orders = []
    for _, row in eligible_rows.iterrows():
        try:
            if not is_funded_account_transaction(row):
                continue
            order = build_cj_order(row, df)
            new_orders.append(order)
        except Exception as e:
            tx_id = row.get("Lv_monetarytransactionId", "UNKNOWN")
            print(f"[WARN] Skipping tx {tx_id}: {e}")

    if not new_orders:
        print("[INFO] No eligible orders to send.")
        return

    print(f"[INFO] Sending {len(new_orders)} orders to CJ (test endpoint)...")
    result = send_orders_to_cj(new_orders)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
