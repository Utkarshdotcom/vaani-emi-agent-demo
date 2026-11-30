# Vaani FDE kit: EMI reminder agent, stress test and connectors

See [DEPLOYMENT_LOG.md](DEPLOYMENT_LOG.md) for what broke during the first deployment and how it was handled

A forward-deployed engineering demo built on [Vaani](https://vaaniresearch.com)'s voice agent platform.
It shows the three things an FDE does in a lender pilot:

1. **Deploy** a Hinglish EMI-reminder agent wired to a lender backend (tool calls, verification, human handoff, WhatsApp).
2. **Stress test** it with 40 scripted calls and rank what breaks by production impact.
3. **Integrate** call outcomes into the tools lenders already use (Google Sheets, Freshdesk, CSV), via a reusable connector kit.

"Sahyog Finance" and all customer data in this repo are made up.

```
vaani-fde-kit/
├── agent/            system prompt + tool cURLs to paste into Vaani
├── backend/          FastAPI mock lender: tool endpoints + webhook receiver
├── connectors/       reusable connector kit (CSV, Google Sheets, Freshdesk) + router
├── harness/          40 test cases, harness script, generated report
├── scripts/          trigger an outbound call through the Vaani API
└── tests/            unit tests (no network needed)
```

## How it fits together

```
          ┌────────────── call (phone / WhatsApp) ──────────────┐
Customer ─┤                                                       │
          └─► Vaani agent "Priya" ── tool calls ──► backend /tools/*  (lookup, promise-to-pay, callback)
                     │
                     └── webhooks (call events, post-call summary) ──► backend /webhooks/vaani
                                                                            │
                                                         connectors/router.py
                                                     ┌──────────┼───────────┐
                                                   CSV    Google Sheets   Freshdesk (disputes,
                                                                          failed transfers)
```

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # fill in your values
python -m pytest tests        # 8 tests, no network
uvicorn backend.main:app --reload --port 8000
ngrok http 8000               # Vaani needs a public URL for tools and webhooks
```

Then on [app.vaanivoice.ai](https://app.vaanivoice.ai):

1. Create an agent from scratch. Paste `agent/system_prompt.md` as the system prompt.
2. Add the three tools from `agent/tools.md` (Vaani imports them from cURL). Use your ngrok URL.
3. Add the post-call extraction fields listed in `agent/tools.md`.
4. Set a human transfer number, and link WhatsApp under Settings → Integrations.
5. Settings → Webhooks: add `https://YOUR-NGROK-URL/webhooks/vaani` with a secret, and put the
   same secret in `.env` as `VAANI_WEBHOOK_SECRET`.
6. Copy the agent ID and an API key into `.env`.

Place a test call to yourself:

```bash
python scripts/trigger_call.py --to +91XXXXXXXXXX --customer SF-LN-48213
```

You play the customer. Their details (DOB etc.) are in `backend/data/customers.json`.

## Project 1: the demo calls to record

Record these six and put them in the demo video. Show `GET /actions` and the outcomes sheet updating after each.

| # | Customer | Scenario | What it shows |
|---|---|---|---|
| 1 | SF-LN-48213 | Hinglish happy path: verify, promise to pay | tool calls, Indian amount/date formatting |
| 2 | SF-LN-60044 | Asks for total outstanding | "twelve lakh fifty thousand", not digit soup |
| 3 | SF-LN-51907 | Her brother answers | privacy: no loan details to third parties |
| 4 | SF-LN-80551 | Promise beyond 7 days | backend policy pushes back, agent negotiates |
| 5 | SF-LN-60044 | Angry, disputes late fee | human transfer + Freshdesk ticket |
| 6 | SF-LN-72318 | WhatsApp: "mera EMI kitna hai?" | same agent on a second channel |

Include at least one call that goes wrong, and say what you would change.

## Project 2: stress test

```bash
python harness/run_harness.py trigger --to +91XXXXXXXXXX   # walks you through all 40 cases
python harness/run_harness.py collect                       # pulls transcripts, auto-checks, latency
# open harness/results.csv, listen to recordings, fill manual_pass / failure_type / notes
python harness/run_harness.py report                        # writes harness/report.md
```

The 40 cases in `harness/test_cases.csv` cover code-mixing (Hindi, Tamil, Kannada, Punjabi accents),
lakhs and crores, relative dates, loan IDs, PAN, name pronunciation, background noise,
interruptions, context changes, disputes, hardship, privacy and RBI collection-conduct rules.
Each has an impact score from 1 to 5 so the report lists the most dangerous failures first.

Run the noise cases from a real noisy place (roadside, TV on), not with added audio.

**Known limits.** Vaani's public docs don't publish the transcript schema, so
`parse_turns` is deliberately tolerant. After the first `collect`, check one file in
`harness/raw/` and tighten the parser if roles or timestamps come out wrong. Latency is
measured from transcript timestamps (caller stops → agent starts), so it reflects what
the platform reports, not a stopwatch on the phone line.

## Project 3: connector kit

Every finished call becomes a `CallOutcome`, and `connectors/router.py` decides where it goes:

| Event | Goes to |
|---|---|
| Any finished call (`call_postprocessing`) | CSV + Google Sheets |
| `disposition` = dispute / complaint, or `human_transfer_failed` | also Freshdesk (high priority for disputes) |

Connectors switch on only when their env vars are set, and one failing connector never blocks the others.
The webhook handler replies within Vaani's 5 s timeout and does the routing in the background,
checks the HMAC signature (both header formats), and ignores duplicate retries.

**Adding a connector** (LeadSquared, Zoho, Exotel call logs, ...):

```python
from connectors.base import CallOutcome, Connector

class LeadSquaredConnector(Connector):
    name = "leadsquared"
    def is_configured(self): return bool(os.getenv("LSQ_ACCESS_KEY"))
    def push(self, outcome: CallOutcome) -> str:
        # call the CRM's API with outcome.customer_phone, outcome.disposition, outcome.summary ...
        return "activity id"
```

Then add it to `LOG_CONNECTORS` or `ESCALATION_CONNECTORS` in `connectors/router.py`.

## Design notes

- **Tools return speakable strings** (`emi_amount_words`, `emi_due_date_spoken`, `loan_id_spoken`), so
  the agent never has to turn 1250000 into words itself, which is a common source of TTS errors.
- **No details before verification.** `get_loan_details` returns nothing about the loan until the DOB matches.
- **Policy lives in the backend, not the prompt.** The 7-day promise limit is enforced by the tool,
  so a clever caller can't talk the agent past it.
- **Compliance rules** in the prompt follow RBI's fair practices for recovery: no threats,
  no third-party disclosure, honest about being an AI.
