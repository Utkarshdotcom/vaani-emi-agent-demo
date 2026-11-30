"""Place an outbound EMI reminder call through Vaani.

Usage:
  python scripts/trigger_call.py --to +91XXXXXXXXXX --customer SF-LN-48213

The call goes to --to (your own phone while testing). Customer details for the
prompt come from backend/data/customers.json, so you can play that customer.
"""
import argparse
import json
import os
import sys
from datetime import date
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.config import load_env  # noqa: E402
from backend.store import find_customer  # noqa: E402

API = "https://api.vaanivoice.ai/api/trigger-call/"  # trailing slash is required


def trigger(to: str, customer: dict, extra_metadata: dict | None = None) -> dict:
    metadata = {
        "customer_name": customer["name"],
        "phone": customer["phone"],
        "loan_id": customer["loan_id"],
        "today": date.today().isoformat(),
        **(extra_metadata or {}),
    }
    body = {
        "agent_id": os.environ["VAANI_AGENT_ID"],
        "medium": "telephony",
        "contact_number": to,
        "name": customer["name"],
        "metadata": metadata,
        "dnd_check_skipped": True,  # testing on your own number only
    }
    resp = requests.post(API, json=body, timeout=30,
                         headers={"X-API-Key": os.environ["VAANI_API_KEY"]})
    if resp.status_code == 422:
        raise SystemExit(f"Validation error: {json.dumps(resp.json(), indent=2)}")
    resp.raise_for_status()
    return resp.json()


def main():
    load_env()
    ap = argparse.ArgumentParser()
    ap.add_argument("--to", required=True, help="Phone to ring, with country code")
    ap.add_argument("--customer", default="SF-LN-48213", help="Loan ID from customers.json")
    args = ap.parse_args()
    customer = find_customer(loan_id=args.customer)
    if not customer:
        raise SystemExit(f"No customer with loan ID {args.customer}")
    print(json.dumps(trigger(args.to, customer), indent=2))


if __name__ == "__main__":
    main()
