# Deployment log: what broke and how I handled it

What happened when I deployed this agent on Vaani's free plan (30 Nov 2026),
written the way I would report a pilot's first week to a customer.

## Status

| Piece | Status |
|---|---|
| Lender backend (3 tools) | Working. Reachable through ngrok, ~100 ms per tool response |
| Agent on Vaani (prompt, voice, tools, variables) | Configured. Greets the right customer by name, follows the call flow |
| Phone deployment | Blocked: no phone number available on the free plan |
| Browser deployment (WebRTC) | Working. Built `scripts/web_call.py` as a workaround |
| Full call with live tool calls | Not yet. Calls end about 11 s in, before the verification step |
| Connector kit (Sheets, Freshdesk, CSV) | Built and unit-tested; not yet fed by live webhooks |

## Issues and fixes

| # | Issue | Cause | What I did | Result |
|---|---|---|---|---|
| 1 | Setup commands failed | Windows PowerShell, not bash (`source`, `cp`, `curl` behave differently) | Rewrote steps for PowerShell (`.venv\Scripts\activate`, `Copy-Item`, `Invoke-RestMethod`) | Fixed |
| 2 | "Unable to connect" testing the backend | Backend wasn't running while testing | Ran backend, ngrok and commands in three separate terminals | Fixed |
| 3 | No outbound phone number | Free plan has no numbers; in-app provisioning not available | Found the `webrtc` medium in Vaani's trigger-call API (no phone needed) and wrote `scripts/web_call.py`, which starts a session and opens it in LiveKit Meet in the browser | Worked around |
| 4 | Web voice bubble and WhatsApp deployment | Marked "Coming Soon" in the dashboard | Dropped WhatsApp from the demo scope | Out of scope for now |
| 5 | 401 "Invalid API key" | Key in `.env` was wrong or incomplete | Checked what the script actually loaded (first/last characters only), replaced the key | Fixed |
| 6 | Call ends ~4 s after the agent's second question | Not yet confirmed. Silence timeout raised to 10 s, but the drop persisted; suspect a session or call-duration limit on browser calls | Used the call transcript, variables tab and ngrok inspector to narrow it down: mic works, variables arrive, agent follows the prompt, the session ends early | Open: next step is to check end reason with Vaani |
| 7 | Agent skipped its self-introduction | Prompt step 2 merged with the consent question | Logged for the stress test: a borrower will ask "kaun bol raha hai?" | Prompt fix pending |
| 8 | Call variables not shown in the dashboard for WebRTC calls | Dashboard's Variables tab lists system fields only | Confirmed variables arrive because the agent greeted "Rohit Sharma" from `{{customer_name}}` | Not a bug, but worth a docs note |

## Notes for the platform team

- A browser test button in the dashboard would remove the need for a script when there is no phone number.
- The trigger-call docs could include a short example of joining a WebRTC session (e.g. with LiveKit Meet).
- For browser calls, the call details would be easier to debug with an explicit end reason.

## Cost

Free credits: about ₹96 at ₹4.79 per minute, roughly 20 minutes of calls. Budgeted
about 8 minutes for demo calls and 10 for the stress test.
