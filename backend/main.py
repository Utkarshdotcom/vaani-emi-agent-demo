"""Mock lender backend for a Vaani EMI-reminder agent.

Two jobs:
  1. Tool endpoints the agent calls mid-conversation (/tools/*).
  2. A webhook receiver for Vaani call events (/webhooks/vaani) that pushes
     outcomes into business tools through the connector kit.

Run:  uvicorn backend.main:app --reload --port 8000
Expose publicly for Vaani with:  ngrok http 8000
"""
import hashlib
import json
import logging
import os
from datetime import date, timedelta

from backend.config import load_env

load_env()  # must run before connectors read their env vars

from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from backend import store  # noqa: E402
from backend.indian_format import amount_in_words, rupees, spoken_date  # noqa: E402
from backend.signature import verify  # noqa: E402
from connectors.router import route  # noqa: E402

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("backend")

TOOL_TOKEN = os.getenv("TOOL_TOKEN", "")
WEBHOOK_SECRET = os.getenv("VAANI_WEBHOOK_SECRET", "")
MAX_PTP_DAYS = int(os.getenv("MAX_PTP_DAYS", "7"))  # lender policy: promise must be within N days

app = FastAPI(title="Sahyog Finance mock backend for Vaani voice agent")


def require_tool_token(x_tool_token: str = Header(default="")):
    """Simple shared secret so random internet traffic can't hit the tools."""
    if TOOL_TOKEN and x_tool_token != TOOL_TOKEN:
        raise HTTPException(status_code=401, detail="bad tool token")


# ---------- Tool 1: look up the loan ----------

class LookupRequest(BaseModel):
    phone: str | None = Field(None, description="Caller phone number with country code")
    loan_id: str | None = Field(None, description="Loan ID if the caller reads it out")
    dob: str | None = Field(None, description="Caller's date of birth, YYYY-MM-DD, for verification")


@app.post("/tools/get-loan-details", dependencies=[Depends(require_tool_token)])
def get_loan_details(req: LookupRequest):
    customer = store.find_customer(phone=req.phone, loan_id=req.loan_id)
    if not customer:
        return {"found": False,
                "say": "Is number ya loan ID se koi loan nahi mila. Please loan ID dobara batayiye."}
    if not store.verify_identity(customer, req.dob):
        # Never reveal loan details before verification (privacy + RBI fair practices).
        return {"found": True, "verified": False,
                "say": "Verification ke liye apni date of birth bata dijiye."}
    return {"found": True, "verified": True, **store.loan_summary(customer)}


# ---------- Tool 2: record a promise to pay ----------

class PromiseRequest(BaseModel):
    loan_id: str
    promised_date: str = Field(..., description="YYYY-MM-DD")
    amount: int | None = Field(None, description="Rupees; defaults to the EMI amount")
    mode: str | None = Field(None, description="UPI / netbanking / branch / cash")


@app.post("/tools/log-promise-to-pay", dependencies=[Depends(require_tool_token)])
def log_promise_to_pay(req: PromiseRequest):
    customer = store.find_customer(loan_id=req.loan_id)
    if not customer:
        return {"ok": False, "say": "Loan ID match nahi hua."}
    try:
        promised = date.fromisoformat(req.promised_date)
    except ValueError:
        return {"ok": False, "say": "Date samajh nahi aayi. Kaunsi date ko payment karenge?"}
    today = date.today()
    if promised < today:
        return {"ok": False, "say": "Yeh date nikal chuki hai. Aage ki koi date batayiye."}
    if promised > today + timedelta(days=MAX_PTP_DAYS):
        latest = today + timedelta(days=MAX_PTP_DAYS)
        return {"ok": False, "policy_limit": latest.isoformat(),
                "say": f"Hum maximum {spoken_date(latest)} tak ka time de sakte hain. Kya us date tak ho jayega?"}
    amount = req.amount or customer["emi_amount"]
    ref = store.log_action("promise_to_pay", customer["loan_id"],
                           {"promised_date": req.promised_date, "amount": amount, "mode": req.mode})
    return {"ok": True, "reference": ref,
            "confirm": f"{rupees(amount)} ({amount_in_words(amount)} rupees) on {spoken_date(promised)}",
            "payment_link": store.loan_summary(customer)["payment_link"]}


# ---------- Tool 3: schedule a callback ----------

class CallbackRequest(BaseModel):
    loan_id: str | None = None
    phone: str | None = None
    preferred_time: str = Field(..., description="Free text, e.g. 'kal shaam 6 baje'")
    reason: str = Field(..., description="already_paid / dispute / wants_human / busy / other")


@app.post("/tools/request-callback", dependencies=[Depends(require_tool_token)])
def request_callback(req: CallbackRequest):
    ref = store.log_action("callback", req.loan_id or req.phone or "unknown",
                           {"preferred_time": req.preferred_time, "reason": req.reason})
    return {"ok": True, "reference": ref,
            "say": f"Theek hai, hamari team aapko {req.preferred_time} call karegi. Reference {ref}."}


# ---------- Webhook receiver ----------

@app.post("/webhooks/vaani")
async def vaani_webhook(request: Request, background: BackgroundTasks,
                        x_webhook_signature: str | None = Header(default=None),
                        x_webhook_event: str | None = Header(default=None)):
    raw = await request.body()
    if x_webhook_event == "webhook_test":
        # Vaani's "Test Connectivity" button sends an unsigned test event. Acknowledge it,
        # but never route it, so real events still need a valid signature.
        log.info("webhook test event received")
        return {"ok": True, "test": True}
    if not verify(raw, x_webhook_signature, WEBHOOK_SECRET):
        raise HTTPException(status_code=401, detail="bad signature")  # 401 = Vaani won't retry
    payload = json.loads(raw)
    body_hash = hashlib.sha256(raw).hexdigest()
    event = payload.get("event") or ("call_postprocessing" if "call_id" in payload else "unknown")
    is_new = store.save_event(body_hash, event, payload.get("call_id"), payload)
    if is_new:
        # Vaani times out lifecycle webhooks after 5 s, so do the slow work after replying.
        background.add_task(_route_and_log, payload)
    return {"ok": True, "duplicate": not is_new}


def _route_and_log(payload: dict):
    for line in route(payload):
        log.info("routed: %s", line)


@app.get("/actions")
def actions():
    """Quick view of promises and callbacks logged by the agent (handy in the demo video)."""
    return store.recent_actions()


@app.get("/health")
def health():
    return {"ok": True}