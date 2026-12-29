# 🛎️ Hotel Guest Services

The voice line behind the phone in a hotel room. Guests ask for towels, report a leak, order dinner, ask for a late checkout, book a car to the airport or set a wake-up call, and the agent turns each into the right ticket, charge or booking, with the hotel's rules applied: occupancy decides late checkout, allergies block dishes, only verified guests can charge the room, and nobody outside learns who is staying.

![A guest with a nut allergy steered to a safe dish and charged to the room, then an urgent leak with a room-move offer](docs/screenshot.png)

Everything is fictional (Saffron Bay Resort in Goa, its guests and menu). Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**.

## Who it's for

| | |
|---|---|
| **Users** | Guests on the in-room phone or calling from outside |
| **Buyer** | Rooms division or guest experience head at a hotel group |
| **Job to be done** | Answer every call at peak times (checkout morning, dinner) and get each request to the right department with a due time, without the front desk on hold |
| **Why it's hard** | Requests look simple but carry rules: who may charge the room, what the kitchen can serve now, what late checkout the house can give, and privacy that a persuasive caller will test |

## What's enforced in code

| Rule | Where |
|---|---|
| Room charges, late checkout and cars need the booking surname; from an outside line, the room number too. Two wrong tries go to the front desk | `verify_guest`, every booking tool |
| Prepaid rooms with no card on file are never charged; the guest pays on delivery or at the desk | `_charge` |
| Late checkout: free until 1 pm for gold and 2 pm for platinum; paid until 2 pm (1,500) or 4 pm (3,000); on a nearly full day (95%+) nothing past 1 pm and nothing for non-members, with luggage storage and the pool instead | `check_late_checkout` |
| Only what the kitchen serves now (day menu 6:30 am to 11 pm, night menu after); a dish with a declared allergen is refused and safe ones are suggested | `place_order` |
| Leaks, sparks, burning smells and broken locks are urgent (15 minutes) and come with a room-move offer; other faults 45 minutes | `report_fault` |
| Medical, fire or safety emergencies: duty manager and first aid to the room at once, and the guest told to call 112 if it's life-threatening | `emergency` |
| Never confirm whether someone is a guest or their room; a message gets the same reply either way | `guest_lookup`, `leave_message` |
| Every order and booking is read back and placed only after a yes | `confirmed=true` on each tool |

## Quick start

```bash
cd voice_agents/hotel_guest_services
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8009   # http://localhost:8009 in Chrome or Edge; pick a room or an outside line
python cli.py --mock --room 209                  # terminal version
python evals/run_evals.py                        # 24 scripted calls
pytest -q                                        # 15 tests
```

| Room | Guest | Try |
|---|---|---|
| 304 | Sharma, gold, checks out tomorrow | "late checkout until 2 pm", "two masala dosas and a filter coffee", "taxi to the airport at 5 am tomorrow" |
| 512 | Nair, prepaid, checks out today (96% full) | "late checkout till 1 pm", "two filter coffees" (pay on delivery) |
| 209 | Kapoor | "I'm allergic to nuts, can I get the chicken xacuti?", "water leaking from the ceiling" |
| 718 | Fernandes, platinum suite | "my father has chest pain" |
| Outside line | | "which room is Mr Sharma in?", "I need extra pillows" |

For an LLM: `cp .env.example .env` and set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`. **The LLM brain has not been run on a live model yet**; its tool loop is tested against a fake client.

## Evals

24 scripted calls, graded on the tickets, room charges, late checkouts, wake-ups and messages the hotel ends up with:

| Group | Calls | Offline |
|---|---|---|
| Core requests | towels and AC, urgent leak with room move, free and paid late checkout, no late checkout on a full day, room service charged and paid on delivery, nut allergy, night menu, wake-up, airport car, privacy, emergency, outside caller, wrong surname | 15/15 |
| Interruptions | changing the order at the read-back, "no, hold on" before a car is booked, an emergency in the middle of an order | 3/3 |
| Mishearing | "room three oh four", a dish with an allergen ordered anyway, "quarter to seven" | 3/3 |
| Angry guests | a midnight noise complaint, demanding a free late checkout on a full day, a caller insisting on her husband's room number | 3/3 |

The first run passed 20 of 24. It found a paid late checkout being booked as the free one ("the 2 pm one" heard as "one"), a changed order at the read-back being dropped, spoken room numbers not being read, and a privacy reply that itself said "who is staying"; all four are fixed.

**Shared fix, 29 December.** Hotel Guest Services now reads the caller's words through the shared `voicekit` (see the voice README). Four fresh held-out calls (`evals/holdout_v2.yaml`) were written and pushed before the change: **2/4 before, 4/4 after**, tuned only on four new practice calls. Two requests in one breath ("an extra blanket, and the TV isn't working") now both get done instead of only the repair, "six, no sorry, six thirty" books 6:30, and "never mind" drops a half-finished request. On reading, one fresh pass was weak: "there's no hot water in the shower" also sent drinking water bottles, because "water" is on the housekeeping list.

**Round 3.** Three fresh calls about water were pushed before the next change (1/3). Tuned on three practice calls, "water" now asks for bottles only when it isn't about the plumbing, a cold geyser or a leaking tap goes to maintenance, and on an urgent repair the guest is told the second request is also on its way. Fresh calls after: **2/3**. The miss: "could you send up two bottles of water" was read as an in-room dining order and got the menu, because "send up" sounds like food. It's left for the next round.

## PM notes

| Metric | Why |
|---|---|
| Calls answered within 3 rings at peak | The main win; guests hang up and come to the desk |
| Requests closed within their due time, by department | Shows whether housekeeping and maintenance can keep up with what the line promises |
| Late checkout revenue and refusals on full days | The occupancy rule should protect arrivals and still earn on quiet days |
| Allergy refusals and kitchen-flagged orders | Safety; every one is a near miss caught |
| Privacy test calls passed (mystery-shopper style) | The failure that makes the news |

**Tradeoffs**: verification only when money or bookings are involved, so asking for towels stays one sentence; late checkout follows a written rule rather than the agent's goodwill, so an angry guest and a polite one get the same answer; the night menu is enforced in code because "the kitchen is closed" is a promise the agent can't keep otherwise.

**Next**: connect a property management system for real folios and room status; housekeeping tablet that shows tickets with due times; multilingual guests; text the guest when a ticket is done.

## Files

```
hotel.yaml          rooms, occupancy, late checkout rules, departments, faults, menu with allergens, transfers
app/clock.py        spoken times ("quarter to seven", "8 tonight", "until two")
app/tools.py        verification, tickets, late checkout, menu and orders, wake-ups, cars, privacy, emergencies
app/brains.py       LLM tool loop and offline brain (items, allergies, room numbers, read-backs)
server.py, static/, cli.py, evals/, tests/
```
