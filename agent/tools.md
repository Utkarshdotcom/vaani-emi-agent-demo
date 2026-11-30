# Tools to add on Vaani

Vaani adds external API tools from a **cURL request** (Agent → Training → External API tools).
It reads the endpoint, headers and body parameters from the cURL, and you write a trigger
description saying when the agent should call it.

Replace `https://YOUR-NGROK-URL` with your public backend URL and `YOUR_TOOL_TOKEN` with the
`TOOL_TOKEN` from your `.env`.

## 1. get_loan_details

```bash
curl -X POST https://YOUR-NGROK-URL/tools/get-loan-details \
  -H "Content-Type: application/json" \
  -H "X-Tool-Token: YOUR_TOOL_TOKEN" \
  -d '{"phone": "+919000000001", "loan_id": "SF-LN-48213", "dob": "1992-04-18"}'
```

**Trigger:** Call this after the caller tells you their date of birth, to verify them and fetch
their EMI amount, due date and overdue days. Pass the caller's phone number, the date of birth in
YYYY-MM-DD format, and the loan ID only if the caller read one out.

## 2. log_promise_to_pay

```bash
curl -X POST https://YOUR-NGROK-URL/tools/log-promise-to-pay \
  -H "Content-Type: application/json" \
  -H "X-Tool-Token: YOUR_TOOL_TOKEN" \
  -d '{"loan_id": "SF-LN-48213", "promised_date": "2026-12-04", "amount": 4850, "mode": "UPI"}'
```

**Trigger:** Call this when a verified caller commits to a specific payment date. Convert
relative dates like "parso" or "next Monday" to YYYY-MM-DD using today's date.

## 3. request_callback

```bash
curl -X POST https://YOUR-NGROK-URL/tools/request-callback \
  -H "Content-Type: application/json" \
  -H "X-Tool-Token: YOUR_TOOL_TOKEN" \
  -d '{"loan_id": "SF-LN-48213", "phone": "+919000000001", "preferred_time": "kal shaam 6 baje", "reason": "busy"}'
```

**Trigger:** Call this when the caller is busy, says they already paid, is not the borrower,
or needs the support team to call back. Reason must be one of: already_paid, dispute,
wants_human, busy, other.

## Post-call analysis (Agent → Analysis)

Add these structured extraction fields so the webhook and connectors get clean data:

| Field | Type | Description |
|---|---|---|
| `disposition` | enum | promise_to_pay, already_paid, dispute, callback, wrong_person, refused, hardship, transferred |
| `loan_id` | string | Loan ID discussed, if any |
| `promised_date` | string | YYYY-MM-DD if a promise was made |
| `language_used` | string | Main language of the caller |
| `sentiment` | enum | positive, neutral, negative, angry |

## Human transfer

Set up the human transfer number in the agent's deployment settings. Vaani sends
`human_transfer_initiated`, `human_transfer_successful` and `human_transfer_failed` webhooks;
the backend routes failed transfers to Freshdesk so nobody is dropped.

## WhatsApp

Settings → Integrations → WhatsApp: link a WhatsApp Business account and choose this agent.
For the demo, show the same agent answering a WhatsApp message like
"mera EMI kitna hai?" and then asking for DOB verification.
