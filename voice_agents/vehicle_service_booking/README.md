# 🔧 Vehicle Service Booking

A phone booking line for a car dealership's workshop. The caller reads out their registration, describes the problem in plain words ("the AC isn't cooling", "it pulls to the left"), and the agent maps that to jobs, quotes an estimate with any free service applied, and offers times that actually fit: the right bay type, a technician with the right skills, opening hours and everything already booked. It handles pickup zones, cancellations with a late-cancellation rule, and hands accident repairs to a human advisor.

![An AC job matched to the AC specialist's free slot, with pickup, booked after a read-back](docs/screenshot.png)

Everything is fictional. Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**.

## Who it's for

| | |
|---|---|
| **Users** | Car owners booking a service, check or repair |
| **Buyer** | Dealer principal / after-sales head of a dealership group |
| **Job to be done** | Fill workshop capacity without advisors spending the morning on the phone, and stop bookings that the workshop can't actually serve |
| **Why it's hard** | A slot isn't just a time: an EV needs the EV bay and a certified technician; an alignment needs the alignment bay; an AC job needs an AC specialist |

## What's enforced in code

| Rule | Where |
|---|---|
| A visit gets one bay of the most specialised type its jobs need (EV > alignment > general) | `app/scheduler.py` |
| The technician must have every skill the jobs need, and be free for the whole duration | `app/scheduler.py` |
| Open 9 am to 6 pm, closed Sundays and January 1; a visit must finish before closing | `app/scheduler.py` |
| A slot is re-checked at booking time (someone else may have taken it) | `slot_still_free` |
| EVs can't be booked for an engine periodic service; "service" on an EV becomes a battery health check | `estimate_cost`, offline brain |
| Free services under warranty remove labour from the estimate; parts are always an estimate needing approval | `estimate_cost` |
| Pickup only in the service zone; if asked for outside it, the caller is told before booking | `book_appointment`, read-back |
| Booking only after a read-back and a yes | `book_appointment(confirmed=...)` |
| Cancelling within 4 hours of the slot carries a 300 rupee fee; you can only cancel your own booking | `cancel_booking` |
| Accident or body damage, insurance claims → advisor callback, no booking | `handoff_to_advisor` |

## Quick start

```bash
cd voice_agents/vehicle_service_booking
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8005    # open http://localhost:8005 in Chrome or Edge
python cli.py --mock                             # terminal version
python evals/run_evals.py                        # 19 scripted calls
pytest -q                                        # 16 tests
```

The demo's clock is Tuesday December 29, 2026 at 11 am. Saturday morning's general bays are already full, so asking for Saturday shows the agent moving to the next open day.

| Registration | Owner | Car | Try |
|---|---|---|---|
| KA03MX4521 | Anil | petrol, 1 free service left, in pickup zone | "needs a regular service", "AC isn't cooling", "cancel my booking" |
| KA51EV0088 | Divya | EV | "the range has dropped", "needs a service" (becomes a battery check) |
| KA01AB7744 | Prakash | diesel, outside pickup zone | "brakes squeak and it pulls left, Thursday afternoon", "service with pickup" |

For an LLM: `cp .env.example .env`, set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`, run the server. **The LLM brain has not been run on a live model yet**; its tool loop is tested against a fake client.

## Evals

10 scripted calls check the booking record, not the wording: the EV job lands on the EV bay with the EV-certified technician, the AC job gets the AC specialist, brakes plus alignment use the alignment bay at the requested time, a full Saturday moves to Monday, pickup outside the zone becomes drop-off (and the caller hears it), accidents go to an advisor, cancellation works, and a declined read-back books nothing. Offline: 10/10.

Harder calls:

| Group | Calls | Offline |
|---|---|---|
| Interruptions | adding an AC job after times are offered, "no wait, make it the second one" at the read-back, "never mind, I'll call later" | 3/3 |
| Mishearing | a plate spelled as letter names ("kay ay oh three em ex ..."), "double seven" in a plate, "two o'clock" | 3/3 |
| Angry customers | a repeat AC fault after a service, "get me your manager", "just book whatever is earliest" | 3/3 |

The first run of these passed 1 of 9. The brain dropped a job added late, ignored a changed slot at the read-back, kept going after "never mind", couldn't read letter names or "o'clock", and tried to book a repeat-fault complaint instead of handing it to an advisor. All are fixed; 19/19 offline now. A same-day booking also no longer promises a reminder "the day before".

## PM notes

| Metric | Why |
|---|---|
| Bookings completed without an advisor | Phone load taken off the service desk |
| Workshop utilisation by bay and technician | Bookings that fit real capacity raise it; a booking that can't be served lowers it |
| No-show and late-cancel rate | Reminders and the fee rule should bring it down |
| Estimate accuracy (estimate vs final invoice) | Trust; big gaps mean the rate card or job mapping needs work |
| Advisor callbacks completed within SLA | Accident and claim calls are high value; they must not be dropped |

**Tradeoffs**: offering three times (spread across the day) instead of the single earliest gives choice without a long list; parts are quoted as an estimate, never a price, because only inspection confirms them; pickup is a yes/no question only when the address qualifies, so nobody is offered something they can't have.

**Next**: integrate the dealer management system's job card; parts availability per job; WhatsApp confirmation with a "reschedule" button; proactive outbound reminders when a car is due by date or kilometres.

## Files

```
app/data.py         fictional vehicles, rate card, bays, technicians, existing bookings, rules
app/scheduler.py    bay-and-skill aware slot finder and booking-time re-check
app/tools.py        lookup, estimate, slots, book, list, cancel, advisor handoff
app/brains.py       LLM tool loop and offline brain (job mapping, slot picking, read-back)
app/dates.py        spoken dates ("Saturday", "tomorrow")
server.py, static/  FastAPI app and the call page
cli.py, evals/, tests/
```
