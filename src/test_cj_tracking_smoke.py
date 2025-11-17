import json
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv
import os

# Load .env from project root
load_dotenv()

CJ_ACCESS_TOKEN = os.getenv("CJ_ACCESS_TOKEN")
ENTERPRISE_ID = int(os.getenv("CJ_ENTERPRISE_ID", "1594199"))
ACTION_ID = int(os.getenv("CJ_ACTION_ID", "504472"))

if not CJ_ACCESS_TOKEN:
    raise RuntimeError("CJ_ACCESS_TOKEN missing in .env")

CJ_TRACKING_URL = "https://tracking.api.cj.com/graphqltest"  # TEST MODE


def main():
    # --- Build a single test order ---
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    test_order = {
        "enterpriseId": ENTERPRISE_ID,
        "actionTrackerId": ACTION_ID,
        "eventTime": now,
        "orderId": "TEST-ORDER-001",
        "cjEvent": "7166ddf3b35b11eb834200a10a1eb972",  # TODO: swap for real test cjevent
        "amount": 25.00,
        "discount": 5.00,
        "currency": "USD",
        "customerStatus": "New",
        "coupon": "Insta15",
    }

    # Build GraphQL mutation string exactly like CJ docs
    mutation = f"""
    mutation {{
      createOrders(newOrders: [{{
        enterpriseId: {test_order['enterpriseId']},
        actionTrackerId: {test_order['actionTrackerId']},
        eventTime: "{test_order['eventTime']}",
        orderId: "{test_order['orderId']}",
        cjEvent: "{test_order['cjEvent']}",
        amount: {test_order['amount']},
        discount: {test_order['discount']},
        verticalParameters: {{
          customerStatus: "{test_order['customerStatus']}"
        }},
        coupon: "{test_order['coupon']}",
        currency: "{test_order['currency']}"
      }}]) {{
        orders {{
          submissionId
          orderReceivedTime
          advertiser {{ enterpriseId }}
          actionTracker {{ id }}
          eventTime
          orderId
          cjEvent
          amount
          discount
          verticalParameters {{ customerStatus }}
          coupon
          currency
        }}
        errors {{
          message
          fields
        }}
      }}
    }}
    """

    headers = {
        "Authorization": f"Bearer {CJ_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }

    print("[INFO] Sending test order to CJ /graphqltest ...")
    resp = requests.post(
        CJ_TRACKING_URL,
        headers=headers,
        data=json.dumps({"query": mutation}),
        timeout=30,
    )

    try:
        data = resp.json()
    except Exception:
        print(f"[ERROR] Non-JSON response: {resp.status_code} {resp.text}")
        return

    print(f"[INFO] HTTP {resp.status_code}")
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
