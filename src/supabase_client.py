# src/supabase_client.py
import json
from datetime import datetime, timezone
from typing import Optional, Dict, Any

import requests

from .config import (
    SUPABASE_URL,
    SUPABASE_SERVICE_KEY,
    SUPABASE_CJ_CLICKS_TABLE,
)


def _supabase_headers() -> Dict[str, str]:
    if not SUPABASE_URL or not SUPABASE_SERVICE_KEY:
        raise RuntimeError("Supabase URL or SERVICE_KEY not set in .env")
    return {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
    }


def get_latest_valid_cjevent_for_email(email: str, created_on: datetime) -> Optional[str]:
    """
    Query Supabase cj_clicks table for the most recent valid cj_event
    for this email where referral_expires_at >= created_on.

    Assumes:
    - Table: SUPABASE_CJ_CLICKS_TABLE (default 'cj_clicks')
    - Columns: email, cj_event, first_seen_at, referral_expires_at
    """
    if not email:
        return None

    if created_on.tzinfo is None:
        created_on = created_on.replace(tzinfo=timezone.utc)
    else:
        created_on = created_on.astimezone(timezone.utc)

    created_iso = created_on.isoformat().replace("+00:00", "Z")

    url = f"{SUPABASE_URL}/rest/v1/{SUPABASE_CJ_CLICKS_TABLE}"

    # PostgREST filters:
    # email = eq.email
    # referral_expires_at >= created_on
    params = {
        "email": f"eq.{email}",
        "referral_expires_at": f"gte.{created_iso}",
        "order": "first_seen_at.desc",
        "limit": "1",
        "select": "cj_event,first_seen_at,referral_expires_at",
    }

    resp = requests.get(url, headers=_supabase_headers(), params=params, timeout=15)
    if resp.status_code != 200:
        # You may want to log this but not crash the whole sync
        print(f"[WARN] Supabase cj_clicks query failed ({resp.status_code}): {resp.text}")
        return None

    try:
        data = resp.json()
    except Exception:
        print(f"[WARN] Supabase cj_clicks returned non-JSON body: {resp.text[:200]}")
        return None

    if not isinstance(data, list) or not data:
        # no matching active click
        return None

    row: Dict[str, Any] = data[0]
    return row.get("cj_event")
