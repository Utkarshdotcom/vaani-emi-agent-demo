"""Mock lender backend: customer lookup plus a SQLite log of promises, callbacks and webhook events."""
import json
import os
import sqlite3
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

from backend.indian_format import amount_in_words, rupees, spell_id, spoken_date

DATA_FILE = Path(__file__).parent / "data" / "customers.json"
DB_PATH = os.getenv("KIT_DB_PATH", str(Path(__file__).parent / "data" / "kit.db"))
PAYMENT_LINK_BASE = os.getenv("PAYMENT_LINK_BASE", "https://pay.example.com/emi")


def _normalise_phone(phone: str) -> str:
    digits = "".join(ch for ch in phone if ch.isdigit())
    return "+91" + digits[-10:] if len(digits) >= 10 else digits


def load_customers() -> list[dict]:
    return json.loads(DATA_FILE.read_text())


def find_customer(phone: str | None = None, loan_id: str | None = None) -> dict | None:
    for c in load_customers():
        if loan_id and c["loan_id"].replace("-", "").upper() == loan_id.replace("-", "").replace(" ", "").upper():
            return c
        if phone and _normalise_phone(c["phone"]) == _normalise_phone(phone):
            return c
    return None


def verify_identity(customer: dict, dob: str | None) -> bool:
    """Compare the caller-supplied date of birth (YYYY-MM-DD) with the record."""
    return bool(dob) and dob.strip() == customer["dob"]


def loan_summary(customer: dict, today: date | None = None) -> dict:
    """Everything the agent needs to speak, pre-formatted for Indian listeners."""
    due = date.fromisoformat(customer["emi_due_date"])
    status = "overdue" if customer["overdue_days"] > 0 else "upcoming"
    return {
        "loan_id": customer["loan_id"],
        "loan_id_spoken": spell_id(customer["loan_id"]),
        "customer_name": customer["name"],
        "product": customer["product"],
        "status": status,
        "emi_amount": customer["emi_amount"],
        "emi_amount_display": rupees(customer["emi_amount"]),
        "emi_amount_words": amount_in_words(customer["emi_amount"]) + " rupees",
        "emi_due_date": customer["emi_due_date"],
        "emi_due_date_spoken": spoken_date(due),
        "overdue_days": customer["overdue_days"],
        "outstanding_display": rupees(customer["outstanding"]),
        "outstanding_words": amount_in_words(customer["outstanding"]) + " rupees",
        "payment_link": f"{PAYMENT_LINK_BASE}/{customer['loan_id']}",
    }


# ---------- SQLite log ----------

def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS actions (
        id TEXT PRIMARY KEY, kind TEXT, loan_id TEXT, payload TEXT, created_at TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS events (
        body_hash TEXT PRIMARY KEY, event TEXT, call_id TEXT, payload TEXT, received_at TEXT)""")
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_action(kind: str, loan_id: str, payload: dict) -> str:
    ref = f"{kind[:3].upper()}-{uuid.uuid4().hex[:6].upper()}"
    with _db() as conn:
        conn.execute("INSERT INTO actions VALUES (?,?,?,?,?)",
                     (ref, kind, loan_id, json.dumps(payload), _now()))
    return ref


def save_event(body_hash: str, event: str, call_id: str | None, payload: dict) -> bool:
    """Store a webhook event. Returns False if this exact body was already seen (a retry)."""
    with _db() as conn:
        try:
            conn.execute("INSERT INTO events VALUES (?,?,?,?,?)",
                         (body_hash, event, call_id, json.dumps(payload), _now()))
            return True
        except sqlite3.IntegrityError:
            return False


def recent_actions(limit: int = 50) -> list[dict]:
    with _db() as conn:
        rows = conn.execute("SELECT id, kind, loan_id, payload, created_at FROM actions "
                            "ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [{"ref": r[0], "kind": r[1], "loan_id": r[2], "payload": json.loads(r[3]),
             "created_at": r[4]} for r in rows]
