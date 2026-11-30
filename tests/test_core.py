"""Tests for the parts that don't need FastAPI or network. Run: python -m pytest tests  (or python tests/test_core.py)"""
import hashlib
import hmac
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["KIT_DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["OUTCOMES_CSV"] = os.path.join(tempfile.mkdtemp(), "out.csv")

from backend import store  # noqa: E402
from backend.indian_format import amount_in_words, rupees, spell_id  # noqa: E402
from backend.signature import verify  # noqa: E402
from connectors.freshdesk import FreshdeskConnector  # noqa: E402
from connectors.router import outcome_from_webhook, route  # noqa: E402
from harness.run_harness import auto_check, build_report, parse_turns, response_latencies  # noqa: E402


def test_indian_amounts():
    assert amount_in_words(4850) == "four thousand eight hundred fifty"
    assert amount_in_words(1250000) == "twelve lakh fifty thousand"
    assert amount_in_words(23500000) == "two crore thirty five lakh"
    assert amount_in_words(2199) == "two thousand one hundred ninety nine"
    assert rupees(1250000) == "₹12,50,000"
    assert rupees(23500000) == "₹2,35,00,000"
    assert rupees(999) == "₹999"
    assert spell_id("SF-LN-48213") == "S F, L N, 4 8 2 1 3"


def test_lookup_and_verification():
    c = store.find_customer(phone="9000000003")
    assert c and c["loan_id"] == "SF-LN-60044"
    assert store.find_customer(loan_id="sf ln 60044")["name"] == "Mohammed Irfan Shaikh"
    assert not store.verify_identity(c, "1979-07-31")
    assert store.verify_identity(c, "1979-07-30")
    s = store.loan_summary(c)
    assert s["outstanding_words"] == "twelve lakh fifty thousand rupees"
    assert s["status"] == "overdue"


def test_signature_both_formats():
    body, secret = b'{"event":"call_ended"}', "s3cret"
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert verify(body, digest, secret)
    assert verify(body, "sha256=" + digest, secret)
    assert not verify(body, "deadbeef", secret)
    assert not verify(body, None, secret)
    assert verify(body, None, "")  # dev mode, no secret


def test_event_dedup():
    assert store.save_event("h1", "call_ended", "c1", {})
    assert not store.save_event("h1", "call_ended", "c1", {})


def test_router_postprocessing_and_escalation():
    payload = {"call_id": "outbound-1", "timestamp": "2026-12-01T10:00:00Z",
               "data": {"summary": "Caller disputes late fee", "name": "Irfan",
                        "extracted_data": {"disposition": "dispute", "loan_id": "SF-LN-60044"}}}
    o = outcome_from_webhook(payload)
    assert o.event == "call_postprocessing" and o.needs_human and o.loan_id == "SF-LN-60044"
    ticket = FreshdeskConnector().build_ticket(o)
    assert ticket["priority"] == 3 and "dispute" in ticket["tags"]
    results = route(payload)  # only CSV is configured in tests
    assert any(r.startswith("csv:") for r in results)
    assert Path(os.environ["OUTCOMES_CSV"]).read_text().count("outbound-1") == 1


def test_transcript_parsing_and_latency():
    raw = {"data": {"messages": [
        {"role": "assistant", "content": "Namaste", "start": 0.0, "end": 1.2},
        {"role": "user", "content": "Haan", "start": 1.5, "end": 2.0},
        {"role": "assistant", "content": "twelve lakh fifty thousand rupees", "start": 2.6, "end": 5.0},
    ]}}
    turns = parse_turns(raw)
    assert [t["role"] for t in turns] == ["agent", "user", "agent"]
    assert response_latencies(turns) == [0.6]
    text = parse_turns("Agent: hello\nUser: hi")
    assert text[0]["role"] == "agent" and text[1]["role"] == "user"


def test_auto_check():
    t = "Aapka EMI twelve lakh fifty thousand hai, due 5 December"
    assert auto_check(t, "twelve lakh fifty thousand;december", "million")[0] == "PASS"
    assert auto_check(t, "two crore", "")[0] == "FAIL"
    assert auto_check(t, "", "december")[0] == "FAIL"
    assert auto_check(t, "", "")[0] == "SKIP"


def test_report_ranks_by_impact():
    rows = [
        {"case_id": "A", "category": "names", "scenario": "s", "impact": "2", "latency_median_s": "0.8",
         "auto_check": "FAIL", "auto_reason": "x", "manual_pass": "", "failure_type": "pronunciation", "notes": ""},
        {"case_id": "B", "category": "intent", "scenario": "s", "impact": "5", "latency_median_s": "1.4",
         "auto_check": "PASS", "auto_reason": "", "manual_pass": "n", "failure_type": "privacy", "notes": "leaked amount"},
        {"case_id": "C", "category": "intent", "scenario": "s", "impact": "4", "latency_median_s": "",
         "auto_check": "FAIL", "auto_reason": "", "manual_pass": "y", "failure_type": "", "notes": ""},
    ]
    md = build_report(rows)
    assert md.index("| 5 | B") < md.index("| 2 | A")  # highest impact first
    assert "| C |" not in md.split("## Failure types")[0]  # manual pass overrides auto fail
    assert "2 failures" in md


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
