"""Talk to the Vaani agent in your browser (WebRTC), no phone number needed.

Usage (Windows):
  python scripts\\web_call.py --customer SF-LN-48213

It asks Vaani for a WebRTC session, then opens LiveKit Meet in your browser
with the session filled in. Allow the microphone, and the agent will start talking.
The token is short-lived, so join within a minute or two.
"""
import argparse
import json
import os
import sys
import webbrowser
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.config import load_env  # noqa: E402
from backend.store import find_customer  # noqa: E402

API = "https://api.vaanivoice.ai/api/trigger-call/"  # trailing slash is required


def start_web_session(customer: dict, extra_metadata: dict | None = None) -> dict:
    body = {
        "agent_id": os.environ["VAANI_AGENT_ID"],
        "medium": "webrtc",
        "metadata": {
            "customer_name": customer["name"],
            "phone": customer["phone"],
            "loan_id": customer["loan_id"],
            "today": date.today().isoformat(),
            **(extra_metadata or {}),
        },
    }
    resp = requests.post(API, json=body, timeout=30, headers={"X-API-Key": os.environ["VAANI_API_KEY"]})
    if resp.status_code >= 400:
        raise SystemExit(f"Vaani returned {resp.status_code}:\n{resp.text}")
    return resp.json()


def find_key(obj, key):
    """The response may nest fields (e.g. under 'output'), so search for them."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            found = find_key(v, key)
            if found:
                return found
    return None


def main():
    load_env(str(Path(__file__).resolve().parents[1] / ".env"))
    ap = argparse.ArgumentParser()
    ap.add_argument("--customer", default="SF-LN-48213", help="Loan ID from backend/data/customers.json")
    ap.add_argument("--no-browser", action="store_true", help="Only print the URL and token")
    args = ap.parse_args()

    customer = find_customer(loan_id=args.customer)
    if not customer:
        raise SystemExit(f"No customer with loan ID {args.customer}")

    out = start_web_session(customer)
    url, token = find_key(out, "connection_url"), find_key(out, "token")
    if not (url and token):
        raise SystemExit("No connection_url/token in the response:\n" + json.dumps(out, indent=2))

    print(f"Playing customer: {customer['name']}  (DOB {customer['dob']})")
    print(f"Room: {find_key(out, 'room_name')}")
    meet = "https://meet.livekit.io/custom?" + urlencode({"liveKitUrl": url, "token": token})
    print("\nIf the browser doesn't open, go to https://meet.livekit.io, choose the 'Custom' tab and paste:")
    print(f"  LiveKit URL: {url}\n  Token: {token}\n")
    if not args.no_browser:
        webbrowser.open(meet)


if __name__ == "__main__":
    main()