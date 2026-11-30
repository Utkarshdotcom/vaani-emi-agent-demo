"""Freshdesk connector: open a ticket when a call needs a human (dispute, failed transfer, complaint).

Setup: set FRESHDESK_DOMAIN (e.g. yourcompany.freshdesk.com) and FRESHDESK_API_KEY.
Uses the Freshdesk v2 REST API: POST /api/v2/tickets with basic auth (api_key:X).
"""
import os

import requests

from connectors.base import CallOutcome, Connector


class FreshdeskConnector(Connector):
    name = "freshdesk"

    def __init__(self):
        self.domain = os.getenv("FRESHDESK_DOMAIN")
        self.api_key = os.getenv("FRESHDESK_API_KEY")
        self.fallback_email = os.getenv("FRESHDESK_REQUESTER_EMAIL", "voice-agent@example.com")

    def is_configured(self) -> bool:
        return bool(self.domain and self.api_key)

    def build_ticket(self, outcome: CallOutcome) -> dict:
        reason = outcome.disposition or outcome.event
        lines = [
            f"Call ID: {outcome.call_id}",
            f"Customer: {outcome.customer_name} ({outcome.customer_phone})",
            f"Loan ID: {outcome.loan_id or 'unknown'}",
            f"Reason: {reason}",
            "",
            "Summary:",
            outcome.summary or "(no summary)",
        ]
        if outcome.extracted:
            lines += ["", "Extracted fields:"] + [f"- {k}: {v}" for k, v in outcome.extracted.items()]
        return {
            "subject": f"[Voice agent] {reason.replace('_', ' ').title()} - {outcome.customer_name or outcome.customer_phone}",
            "description": "<br>".join(lines),
            "email": self.fallback_email,
            "phone": outcome.customer_phone or None,
            "name": outcome.customer_name or None,
            "priority": 3 if outcome.disposition == "dispute" else 2,  # 3 = High, 2 = Medium
            "status": 2,  # Open
            "tags": ["voice-agent", reason],
        }

    def push(self, outcome: CallOutcome) -> str:
        resp = requests.post(
            f"https://{self.domain}/api/v2/tickets",
            auth=(self.api_key, "X"),
            json={k: v for k, v in self.build_ticket(outcome).items() if v is not None},
            timeout=10,
        )
        resp.raise_for_status()
        return f"ticket #{resp.json().get('id')}"
