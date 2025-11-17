# src/cj_client.py (core part)
import json
from typing import Any, Dict, List

import requests

from .config import CJ_ACCESS_TOKEN

CJ_TRACKING_URL = "https://tracking.api.cj.com/graphqltest"  # use test endpoint first!


def send_orders_to_cj(new_orders: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Send batch of orders using the createOrders(newOrders: [...]) mutation
    exactly like in CJ docs.
    """
    # Build the newOrders array as a GraphQL literal.
    # All keys are known, values are simple scalars, so we can format safely.
    order_snippets = []
    for o in new_orders:
        coupon_line = ""
        if "coupon" in o and o["coupon"]:
            # Assuming coupon codes are simple (letters/numbers); if they might have quotes,
            # we'd escape them here.
            coupon_line = f'          coupon: "{o["coupon"]}",\n'

        snippet = f"""
            {{
              enterpriseId: {o['enterpriseId']},
              actionTrackerId: {o['actionTrackerId']},
              eventTime: "{o['eventTime']}",
              orderId: "{o['orderId']}",
              cjEvent: "{o['cjEvent']}",
              amount: {o['amount']},
              discount: {o['discount']},
              verticalParameters: {{
                customerStatus: "{o['verticalParameters']['customerStatus']}"
              }},
    {coupon_line}          currency: "{o['currency']}"
            }}
            """
        order_snippets.append(snippet)

    orders_block = ",\n".join(order_snippets)

    query = f"""
        mutation {{
          createOrders(newOrders: [
            {orders_block}
          ]) {{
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

    resp = requests.post(CJ_TRACKING_URL, headers=headers, data=json.dumps({"query": query}), timeout=30)

    try:
        data = resp.json()
    except Exception:
        raise RuntimeError(f"CJ Tracking API returned non-JSON: {resp.status_code} {resp.text}")

    if resp.status_code != 200:
        raise RuntimeError(f"CJ Tracking API HTTP {resp.status_code}: {data}")

    if "errors" in data and data["errors"]:
        raise RuntimeError(f"GraphQL-level errors: {data['errors']}")

    return data