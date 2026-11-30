"""Turn raw Vaani webhook payloads into CallOutcomes and send them to the right connectors.

Routing rules (edit these per customer):
  - every finished call (call_postprocessing)          -> CSV + Google Sheets
  - calls that need a human (dispute, failed transfer)  -> also Freshdesk
"""
import logging

from connectors.base import CallOutcome
from connectors.csv_local import LocalCSVConnector
from connectors.freshdesk import FreshdeskConnector
from connectors.google_sheets import GoogleSheetsConnector

log = logging.getLogger("router")

LOG_CONNECTORS = [LocalCSVConnector(), GoogleSheetsConnector()]
ESCALATION_CONNECTORS = [FreshdeskConnector()]

HUMAN_DISPOSITIONS = {"dispute", "complaint", "harassment_claim", "transfer_failed"}


def _first(d: dict, *keys, default=""):
    """Return the first non-empty value among several possible key names.

    Vaani's docs don't publish every field name in the postprocessing payload,
    so we look in a few likely places. Adjust after inspecting a real payload
    (they are all saved in backend/data/kit.db -> events).
    """
    for k in keys:
        cur = d
        for part in k.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
        if cur not in (None, ""):
            return cur
    return default


def outcome_from_webhook(payload: dict) -> CallOutcome:
    data = payload.get("data") or {}
    extracted = _first(data, "extracted_data", "entities", "extractions", default={}) or {}
    if not isinstance(extracted, dict):
        extracted = {"raw": extracted}
    event = payload.get("event") or ("call_postprocessing" if "call_id" in payload else "unknown")
    disposition = str(_first(extracted, "disposition", "call_outcome", default="")).lower()
    if event == "human_transfer_failed":
        disposition = "transfer_failed"
    return CallOutcome(
        call_id=str(payload.get("call_id") or _first(data, "call_id", default="")),
        event=event,
        timestamp=str(payload.get("timestamp", "")),
        customer_phone=str(payload.get("to") or _first(data, "to", "contact_number", "phone", default="")),
        customer_name=str(_first(data, "name", "metadata.customer_name", default="")),
        loan_id=str(_first(extracted, "loan_id", default="") or _first(data, "metadata.loan_id", default="")),
        disposition=disposition,
        summary=str(_first(data, "summary", "call_summary", default="")),
        duration_s=_first(data, "call_duration", default=None),
        needs_human=disposition in HUMAN_DISPOSITIONS,
        extracted=extracted,
    )


def route(payload: dict) -> list[str]:
    """Push one webhook payload to every configured connector it should reach. Returns a log of results."""
    outcome = outcome_from_webhook(payload)
    targets = []
    if outcome.event in ("call_postprocessing", "human_transfer_failed"):
        targets += LOG_CONNECTORS
    if outcome.needs_human:
        targets += ESCALATION_CONNECTORS

    results = []
    for c in targets:
        if not c.is_configured():
            continue
        try:
            results.append(f"{c.name}: {c.push(outcome)}")
        except Exception as exc:  # one broken tool must not block the others
            log.exception("connector %s failed", c.name)
            results.append(f"{c.name}: FAILED ({exc})")
    return results
