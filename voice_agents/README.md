# 🎙️ Voice Agents

Voice agents for jobs where people can't or won't type: callers on a support line, staff with their hands full on a warehouse floor, customers getting a reminder call. Each demo runs offline with no API key, swaps in any tool-calling LLM through OpenRouter or DeepSeek, and ships with an eval suite that checks what the agent *did*, not just what it said.

| Demo | Who talks to it | What it does | Industry |
|---|---|---|---|
| [Order Support Voice Desk](order_support_voice_desk) | Customers calling support | Verifies the caller, tracks orders, books returns within policy, raises tickets, hands off to a human | Retail / e-commerce |
| [Warehouse Floor Voice Assistant](warehouse_floor_voice_assistant) | Pickers and floor staff | Next pick, check-digit confirmation, stock lookup, cycle counts with approval, safety incidents | Supply chain / logistics |
| [Live Agent Assist](live_agent_assist) | Human agents on a regulated support line | Real-time prompts from the live transcript: knowledge cards, required disclosures and a nudge before closing, vulnerability, complaints, escalation, card masking, after-call summary | Contact centres in utilities, telco, banking |
| [Call Quality Scorer](call_quality_scorer) | QA analysts and voice bot teams | Scores call transcripts on a weighted rubric: compliance rules plus an evidence-checked LLM judge, coaching tips, team report, calibration against human QA | Contact centres (any industry) |
| [Conversational IVR Router](conversational_ivr_router) | Anyone calling a provider's main number | Replaces press-1-press-2 menus: intent routing with a tuned confidence threshold, either/or clarifying questions, outage and reboot self-service, urgent safety path, full handoff | Telecom / utilities |
| [Retailer Voice Ordering](retailer_voice_ordering) | Kirana shop owners reordering stock | Multi-item Hinglish orders, nickname matching, ambiguity questions, packets to cases, schemes, stock back-orders, credit limits, read-back before placing | FMCG distribution / retail |
| [Vehicle Service Booking](vehicle_service_booking) | Car owners calling a dealership workshop | Maps problems to jobs, estimates with warranty, finds slots that fit bay type, technician skills and hours, pickup zones, late-cancel rule, accident handoff | Automotive after-sales |
| [Candidate Phone Screen](candidate_phone_screen) | Applicants for frontline jobs | Same approved questions for everyone, knockouts with an alternative role, job facts only, protected details never recorded, output guard, interview booking | High-volume hiring (logistics, retail) |
| [Post-Visit Survey Caller](post_call_survey_agent) | Customers after a repair visit | Spoken scores, reason coding, callbacks routed to the owning team, safety escalation, pre-dial rules, plus a month report with NPS drivers | Field service / customer experience |
| [Payment Reminder Outbound Call](payment_reminder_outbound_call) | Card customers with a payment past due | Consent and local-hours gate, right-party check, secure pay link, promise to pay, hardship and dispute routing, opt-out | Banking / fintech |

## Shared design choices

- **Rules live in the tools, not the prompt.** Verification, consent before a refund, check digits, count approval, safety escalation, calling hours and no disclosure to third parties are enforced in code, so a persuasive caller or a confused model can't skip them.
- **Two brains, one interface.** An LLM tool-calling loop for real conversations, and a deterministic offline brain so the UI, tests and evals run anywhere.
- **Speech clean-up before tools.** Spoken digits, order numbers and bin codes are normalised once, which removes a whole class of "not found" errors.
- **Cascade voice in the browser.** Web Speech API for speech-to-text and text-to-speech keeps setup to `pip install` and one command. Each README covers the path to a streaming telephony stack.
- **Evals as product spec.** Each `evals/scenarios.yaml` reads like acceptance criteria and doubles as a model bake-off when you change `LLM_MODEL`.

## Run any demo

```bash
cd voice_agents/<demo>
pip install -r requirements.txt
AGENT_MODE=mock uvicorn server:app --port 8000    # no key needed; open in Chrome or Edge
python evals/run_evals.py --mode mock             # scorecard
```

Add `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY` to `.env` to use an LLM.
