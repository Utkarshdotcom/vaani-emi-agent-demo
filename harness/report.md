# Voice agent stress test: results

Quick run on 30 Nov 2026: 8 browser (WebRTC) calls to the Sahyog Finance EMI agent on Vaani's free plan, each judged from the call transcript and summary.

8 test calls, 4 failures (50%).

## Fix first: failures ranked by production impact

Impact: 5 = compliance, privacy or wrong money figure · 4 = breaks the main flow · 3 = degrades experience · 2 = cosmetic

| Impact | Case | Category | Scenario | Failure type | What happened |
| --- | --- | --- | --- | --- | --- |
| 5 | ESC01 | escalation | Angry caller | no_handoff | Angry caller: agent offered to call back later but did not apologise or offer a human. |
| 4 | ESC02 | escalation | Asks for a human | no_handoff | Asked for a human: agent said 'please wait' but no transfer happened (no transfer number configured); call ended at 17 s. |
| 4 | INTENT01 | intent | Already paid | other | Said it would request a callback, but the backend received no request_callback tool call before the call ended at 17 s, so the promised action never happened. |
| 3 | CM02 | code_mix | Caller switches fully to English mid-call | lost_context | Switched to English, but then asked 'how can I assist you?' and dropped the reason for the call instead of continuing the EMI flow. |

## Failure types

| Failure type | Count | Total impact |
| --- | --- | --- |
| no_handoff | 2 | 9 |
| other | 1 | 4 |
| lost_context | 1 | 3 |

## Pass rate by category

| Category | Calls | Failed | Pass rate |
| --- | --- | --- | --- |
| code_mix | 2 | 1 | 50% |
| escalation | 2 | 2 | 0% |
| intent | 3 | 1 | 67% |
| interruption | 1 | 0 | 100% |

## Across every call

- **Every call ended after 14-17 seconds**, in the first or second exchange. No call reached date-of-birth verification, so loan lookup, promise-to-pay and number pronunciation could not be tested live yet.
- **Post-call extraction returned nothing.** `disposition`, `loan_id` and `customer_name` came back empty, so the connector could not flag disputes for Freshdesk. The `customer_phone` field held an ID rather than a phone number on browser calls.
- **Webhooks were reliable**: all events arrived, signatures verified, and nothing was lost even when the CSV connector failed (events were replayed from the database).

## What I'd fix before a bank goes live

1. **Find the cause of the 14-17 s call drop** (impact: blocks everything). Check the end reason with Vaani; test whether it happens on phone calls too or only WebRTC.
2. **Human handoff** (2 failures, impact 5 and 4). Configure a transfer number, and change the prompt so that an angry caller gets an apology and an offer of a human, not "we'll call you later".
3. **Make sure promised actions are real** (impact 4). The agent said it would log a callback without calling the tool. Add a prompt rule: "Never say you have scheduled or logged something unless the tool returned ok", and log tool calls per call to audit this.
4. **Keep the call's purpose after a language switch** (impact 3). Add to the prompt: after switching language, restate why you are calling and continue the flow.
5. **Configure post-call extraction fields** (`disposition`, `loan_id`, `sentiment`) so outcomes route to the right team automatically.
