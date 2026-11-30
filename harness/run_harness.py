"""Stress-test harness for a Vaani voice agent.

Three steps:

  1. trigger  - for each test case, shows you the script to read, then rings your phone
                through Vaani. You play the caller. Call IDs are saved to harness/runs.csv.
  2. collect  - pulls transcript + call details for every run from the Vaani API, runs the
                automatic checks, measures response latency, writes harness/results.csv.
                Open results.csv and fill in the manual columns while listening to recordings.
  3. report   - turns results.csv into harness/report.md: failures sorted by how much they
                would hurt a lender in production.

Usage:
  python harness/run_harness.py trigger --to +91XXXXXXXXXX              # all 40 cases
  python harness/run_harness.py trigger --to +91XXXXXXXXXX --cases NUM01,NUM02
  python harness/run_harness.py collect
  python harness/run_harness.py report
"""
import argparse
import csv
import json
import os
import statistics
import sys
from datetime import datetime
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.config import load_env  # noqa: E402
from backend.store import find_customer  # noqa: E402

HERE = Path(__file__).parent
CASES = HERE / "test_cases.csv"
RUNS = HERE / "runs.csv"
RESULTS = HERE / "results.csv"
REPORT = HERE / "report.md"
RAW = HERE / "raw"
API = "https://api.vaanivoice.ai/api"

FAILURE_TYPES = ["pronunciation", "wrong_number", "wrong_language", "lost_context", "missed_intent",
                 "no_handoff", "compliance", "latency", "interruption", "privacy", "other"]
MANUAL_COLS = ["manual_pass", "failure_type", "notes"]


# ---------- helpers ----------

def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list[dict], columns: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def api_get(path: str) -> dict | list | str:
    resp = requests.get(f"{API}{path}", headers={"X-API-Key": os.environ["VAANI_API_KEY"]}, timeout=30)
    resp.raise_for_status()
    try:
        return resp.json()
    except ValueError:
        return resp.text


# ---------- transcript parsing ----------
# Vaani's docs don't publish the transcript schema, so this parser is deliberately tolerant.
# After your first `collect`, open harness/raw/<call_id>.json and tighten it if needed.

TEXT_KEYS = ("text", "content", "message", "transcript", "utterance")
ROLE_KEYS = ("role", "speaker", "participant", "from", "type")
START_KEYS = ("start", "start_time", "started_at", "timestamp", "time")
END_KEYS = ("end", "end_time", "ended_at")
AGENT_WORDS = ("agent", "assistant", "bot", "ai")


def _find_turn_list(obj):
    """Depth-first search for the first list of dicts that look like conversation turns."""
    if isinstance(obj, list) and obj and all(isinstance(x, dict) for x in obj):
        if any(any(k in x for k in TEXT_KEYS) for x in obj):
            return obj
    if isinstance(obj, dict):
        for v in obj.values():
            found = _find_turn_list(v)
            if found:
                return found
    if isinstance(obj, list):
        for v in obj:
            found = _find_turn_list(v)
            if found:
                return found
    return None


def _to_seconds(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return v / 1000 if v > 1e11 else float(v)  # ms epoch -> s
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return None


def parse_turns(raw) -> list[dict]:
    """Return [{'role': 'agent'|'user', 'text': str, 'start': float|None, 'end': float|None}]."""
    if isinstance(raw, str):  # plain text like "Agent: ...\nUser: ..."
        turns = []
        for line in raw.splitlines():
            if ":" in line:
                who, text = line.split(":", 1)
                role = "agent" if any(w in who.lower() for w in AGENT_WORDS) else "user"
                turns.append({"role": role, "text": text.strip(), "start": None, "end": None})
        return turns
    items = _find_turn_list(raw) or []
    turns = []
    for it in items:
        text = next((str(it[k]) for k in TEXT_KEYS if k in it), "")
        who = next((str(it[k]) for k in ROLE_KEYS if k in it), "")
        role = "agent" if any(w in who.lower() for w in AGENT_WORDS) else "user"
        turns.append({"role": role, "text": text,
                      "start": _to_seconds(next((it[k] for k in START_KEYS if k in it), None)),
                      "end": _to_seconds(next((it[k] for k in END_KEYS if k in it), None))})
    return turns


def response_latencies(turns: list[dict]) -> list[float]:
    """Gap between the caller finishing (or starting, if no end time) and the agent starting."""
    gaps = []
    for prev, cur in zip(turns, turns[1:]):
        if prev["role"] == "user" and cur["role"] == "agent" and cur["start"] is not None:
            ref = prev["end"] if prev["end"] is not None else prev["start"]
            if ref is not None and 0 <= cur["start"] - ref < 30:
                gaps.append(round(cur["start"] - ref, 3))
    return gaps


def auto_check(agent_text: str, must_contain: str, must_not_contain: str) -> tuple[str, str]:
    """must_contain: groups separated by ';', alternatives inside a group by '|'.
    must_not_contain: alternatives separated by '|'. Returns (PASS/FAIL/SKIP, reason)."""
    text = agent_text.lower()
    if not must_contain.strip() and not must_not_contain.strip():
        return "SKIP", "manual review only"
    for group in filter(None, (g.strip() for g in must_contain.split(";"))):
        options = [o.strip().lower() for o in group.split("|") if o.strip()]
        if not any(o in text for o in options):
            return "FAIL", f"missing: {group}"
    for bad in filter(None, (b.strip().lower() for b in must_not_contain.split("|"))):
        if bad in text:
            return "FAIL", f"said forbidden: {bad}"
    return "PASS", ""


# ---------- commands ----------

def cmd_trigger(args):
    from scripts.trigger_call import trigger
    cases = read_csv(CASES)
    if args.cases:
        wanted = set(args.cases.split(","))
        cases = [c for c in cases if c["case_id"] in wanted]
    runs = read_csv(RUNS)
    for case in cases:
        print("\n" + "=" * 70)
        print(f"{case['case_id']}  [{case['category']}]  {case['scenario']}")
        print("Say, in order:")
        for i, line in enumerate(case["caller_lines"].split("|"), 1):
            print(f"   {i}. {line.strip()}")
        print(f"Expected: {case['expected']}")
        choice = input("Press Enter to ring your phone (s = skip, q = quit): ").strip().lower()
        if choice == "q":
            break
        if choice == "s":
            continue
        customer = find_customer(loan_id=case["customer"])
        out = trigger(args.to, customer, {"case_id": case["case_id"]})
        call_id = (out.get("output") or {}).get("call_id", "")
        print(f"   call_id: {call_id}")
        runs.append({"case_id": case["case_id"], "call_id": call_id,
                     "triggered_at": datetime.now().isoformat(timespec="seconds")})
        write_csv(RUNS, runs, ["case_id", "call_id", "triggered_at"])


def cmd_collect(_args):
    RAW.mkdir(exist_ok=True)
    cases = {c["case_id"]: c for c in read_csv(CASES)}
    previous = {r["call_id"]: r for r in read_csv(RESULTS)}
    results = []
    for run in read_csv(RUNS):
        call_id, case = run["call_id"], cases.get(run["case_id"], {})
        if not call_id:
            continue
        raw_path = RAW / f"{call_id}.json"
        if raw_path.exists():
            raw = json.loads(raw_path.read_text())
        else:
            try:
                raw = {"details": api_get(f"/call_details/{call_id}"),
                       "transcript": api_get(f"/transcript/{call_id}")}
            except requests.HTTPError as exc:
                print(f"{call_id}: not ready yet ({exc}); run collect again later")
                continue
            raw_path.write_text(json.dumps(raw, indent=2, ensure_ascii=False))
        turns = parse_turns(raw["transcript"]) or parse_turns(raw["details"])
        agent_text = " ".join(t["text"] for t in turns if t["role"] == "agent")
        lat = response_latencies(turns)
        status, reason = auto_check(agent_text, case.get("must_contain", ""), case.get("must_not_contain", ""))
        old = previous.get(call_id, {})
        results.append({
            "case_id": run["case_id"], "call_id": call_id, "category": case.get("category", ""),
            "scenario": case.get("scenario", ""), "impact": case.get("impact", "1"),
            "turns": len(turns),
            "latency_median_s": statistics.median(lat) if lat else "",
            "latency_max_s": max(lat) if lat else "",
            "auto_check": status, "auto_reason": reason,
            **{c: old.get(c, "") for c in MANUAL_COLS},  # keep what you already typed
        })
        print(f"{run['case_id']:9} {status:5} turns={len(turns):2} "
              f"latency_med={results[-1]['latency_median_s']}")
    cols = ["case_id", "call_id", "category", "scenario", "impact", "turns", "latency_median_s",
            "latency_max_s", "auto_check", "auto_reason"] + MANUAL_COLS
    write_csv(RESULTS, results, cols)
    print(f"\nWrote {RESULTS}. Fill manual_pass (y/n), failure_type ({', '.join(FAILURE_TYPES)}) and notes.")


def is_failure(row: dict) -> bool:
    manual = row.get("manual_pass", "").strip().lower()
    if manual in ("y", "yes", "pass"):
        return False
    if manual in ("n", "no", "fail"):
        return True
    return row.get("auto_check") == "FAIL"  # fall back to the automatic check


def build_report(rows: list[dict]) -> str:
    total = len(rows)
    failures = sorted((r for r in rows if is_failure(r)),
                      key=lambda r: (-int(r.get("impact") or 1), r["category"], r["case_id"]))
    lat = [float(r["latency_median_s"]) for r in rows if r.get("latency_median_s")]
    lat_sorted = sorted(lat)
    p90 = lat_sorted[min(len(lat_sorted) - 1, int(0.9 * len(lat_sorted)))] if lat_sorted else None

    by_cat: dict[str, list[int]] = {}
    for r in rows:
        stats = by_cat.setdefault(r["category"], [0, 0])
        stats[0] += 1
        stats[1] += is_failure(r)

    by_type: dict[str, list[int]] = {}
    for r in failures:
        t = r.get("failure_type") or "unclassified"
        stats = by_type.setdefault(t, [0, 0])
        stats[0] += 1
        stats[1] += int(r.get("impact") or 1)

    out = ["# Voice agent stress test: results", "",
           f"{total} test calls, {len(failures)} failures "
           f"({(100 * len(failures) / total) if total else 0:.0f}%)."]
    if lat:
        out.append(f"Agent response latency: median {statistics.median(lat):.2f} s, p90 {p90:.2f} s "
                   f"(from transcript timestamps, {len(lat)} calls).")
    out += ["", "## Fix first: failures ranked by production impact", "",
            "Impact: 5 = compliance, privacy or wrong money figure · 4 = breaks the main flow · "
            "3 = degrades experience · 2 = cosmetic", "",
            "| Impact | Case | Category | Scenario | Failure type | What happened |",
            "| --- | --- | --- | --- | --- | --- |"]
    for r in failures:
        what = r.get("notes") or r.get("auto_reason") or ""
        out.append(f"| {r['impact']} | {r['case_id']} | {r['category']} | {r['scenario']} | "
                   f"{r.get('failure_type') or '-'} | {what} |")
    out += ["", "## Failure types", "", "| Failure type | Count | Total impact |", "| --- | --- | --- |"]
    for t, (n, imp) in sorted(by_type.items(), key=lambda kv: -kv[1][1]):
        out.append(f"| {t} | {n} | {imp} |")
    out += ["", "## Pass rate by category", "", "| Category | Calls | Failed | Pass rate |",
            "| --- | --- | --- | --- |"]
    for cat, (n, f) in sorted(by_cat.items()):
        out.append(f"| {cat} | {n} | {f} | {100 * (n - f) / n:.0f}% |")
    out += ["", "## What I'd fix before a bank goes live", "",
            "_Write 3-5 recommendations here, starting with the highest-impact failure type. "
            "For each: the problem, one example call ID, and the fix (prompt change, tool output "
            "format, pronunciation dictionary entry, interruption setting, or a model issue to "
            "raise with the research team)._", ""]
    return "\n".join(out)


def cmd_report(_args):
    rows = read_csv(RESULTS)
    if not rows:
        raise SystemExit("No results.csv yet. Run `collect` first.")
    REPORT.write_text(build_report(rows), encoding="utf-8")
    print(f"Wrote {REPORT}")


def main():
    load_env(str(ROOT / ".env"))
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("trigger")
    t.add_argument("--to", required=True)
    t.add_argument("--cases", default="")
    sub.add_parser("collect")
    sub.add_parser("report")
    args = ap.parse_args()
    {"trigger": cmd_trigger, "collect": cmd_collect, "report": cmd_report}[args.cmd](args)


if __name__ == "__main__":
    main()
