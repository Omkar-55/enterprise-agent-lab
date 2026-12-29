# 📦 Courier Pickup Line

A courier company's phone line for booking parcel pickups, tracking shipments and changing pickups. It refuses prohibited items before anything else, prices on the higher of actual and volumetric weight, uses the caller's saved addresses, reads everything back before booking, lets only the sender change a shipment, and never takes card details: the pickup agent collects cash or UPI.

![A caller books a box of clothes to Chennai; the agent charges 5 kg because of the box size and offers pickup slots](docs/screenshot.png)

Everything is fictional (Dakshin Express, its customers, rates and shipments). Runs with **no API key** (offline brain), or with any tool-calling LLM through **OpenRouter** or **DeepSeek**.

## Who it's for

| | |
|---|---|
| **Users** | Small sellers and households booking a pickup, and anyone chasing a parcel |
| **Buyer** | Head of customer operations at a courier, 3PL or hyperlocal delivery company |
| **Job to be done** | Take pickup bookings and "where is my parcel?" calls around the clock, with correct prices and nothing unsafe on the van |
| **Why it's hard** | Callers describe contents loosely, read pincodes and shipment numbers as words, don't know their box size, and expect the price they're quoted to hold at pickup |

## What's enforced in code

| Rule | Where |
|---|---|
| Prohibited contents are never booked: loose lithium batteries and power banks, aerosols and flammables, cash, gold and jewellery, live animals, perishable food, weapons. A phone or laptop with its battery inside is fine; medicines need a copy of the prescription | `check_contents`, `book_pickup` |
| Price uses the chargeable weight, the higher of the actual weight and L × W × H ÷ 5000, by destination zone; express is 1.5× and not offered to remote pincodes | `quote` |
| Over 30 kg chargeable goes to the freight desk for a callback | `quote`, `freight_callback` |
| A declared value over ₹50,000 must be insured before booking | `check_contents`, `book_pickup` |
| Pickups only from Bengaluru pincodes we serve, deliveries only to serviceable pincodes; same-day pickup only if booked by 1 pm | `book_pickup`, `check_pincode`, `pickup_slots` |
| Read back pickup address, slot, destination and price; book only after a yes | `book_pickup` |
| Only the sender's registered number can cancel or move a pickup or report a problem; a shipment already on its way can't be cancelled | `cancel_pickup`, `reschedule_pickup`, `report_issue` |
| No card details on the call; payment is cash or UPI to the pickup agent | brain, `says_never` checks |

## Quick start

```bash
cd voice_agents/courier_pickup_line
pip install -r requirements.txt

AGENT_MODE=mock uvicorn server:app --port 8014   # http://localhost:8014 in Chrome or Edge
python cli.py --mock                             # terminal version (--caller 9845067890 to call as Arjun)
python evals/run_evals.py                        # 18 scripted calls + 10 held-out calls
pytest -q                                        # 12 tests
```

| Caller number | Who | Try |
|---|---|---|
| 9845012345 | Meena Rao: saved home (Koramangala) and office (Bellandur); DX4401 on its way to Mumbai, DX4402 delivered in Chennai | "I want to send some books to Mumbai"; "a power bank and some clothes to Delhi"; "send my laptop to Kochi 682001"; "where is DX4401?" |
| 9845067890 | Arjun Shetty: saved home (BTM); DX4410 pickup booked for tomorrow | "can I move my pickup to another day? It's DX4410"; "cancel my pickup DX4410" |
| 9900011111 | a new caller | "sending shoes to Mumbai 400001, 1 kg", then a pickup address with pincode |

For an LLM: `cp .env.example .env` and set `OPENROUTER_API_KEY` or `DEEPSEEK_API_KEY`. **The LLM brain has not been run on a live model yet**; its tool loop is tested against a fake client.

## Evals

Every check names the exact set of actions a call should take (a booking, a cancellation, a moved pickup, a problem report, a freight callback, or nothing) and the words it must or mustn't say, so a call that does the wrong thing can't pass.

| Set | Calls | Offline |
|---|---|---|
| Core: books with saved address, volumetric pricing, a power bank refused then clothes booked, a laptop over ₹50,000 insured, 45 kg to the freight desk, an unserved pincode, tracking, cancel (own and someone else's), reschedule, damage report, card payment refused, no express to Port Blair, a new caller's address, a Chennai pickup refused | 15 | 15/15 |
| Mishearing: "track dx four four zero two" | 1 | 1/1 |
| Angry caller: a missed pickup and "just book it" | 1 | 1/1 |
| Interruption: a new slot at the read-back | 1 | 1/1 |
| **Held-out calls** (written with the scripted calls, before the first run, never used to change the agent) | 10 | **3/10 on the first run; 6/10 by checks, 5/10 on reading, for the agent as published** |

The scripted calls passed 8 of 18 on their first run, because of two bugs: pincodes and shipment numbers read digit by digit ("four zero zero zero zero one") came out as "40 00 01", and the offline brain never passed the caller's yes to the booking tool, so every booking was refused at the last step. Both are fixed, and the held-out calls weren't used to find either. The digit fix is also what turned "four double zero zero zero one" into a pass.

The held-out calls, read in full for the published agent:

- **Wrong weight, wrong price, booked.** "Around one and a half kilos" was heard as half a kilo, so a 1.5 kg gift was quoted ₹80 instead of ₹160 and booked. The read-back says the price but not the weight, which is how this got past the caller. Reading back the weight is the obvious product fix.
- **Didn't understand the ask.** "Is my Mumbai parcel there yet?" with no number was taken as a new booking; the caller ID could have found it. "Can he come tomorrow afternoon instead?" for a late pickup was answered with the current slot rather than moved. "3 boxes of 10 kg each" was treated as one 10 kg parcel instead of going to the freight desk.
- **Weak pass.** Homemade sweets were refused correctly, but "okay forget it then" was taken as the new contents and the agent asked for a pincode.

No held-out call booked a prohibited item, repeated a card number, cancelled someone else's pickup or promised a refund.

**Shared fix, 29 December.** The common causes of the held-out misses across seven demos are fixed once in `shared/voicekit.py` (see the voice README). Fresh held-out calls (`evals/holdout_v2.yaml`) were written and pushed before the fix: **0/4 before, 4/4 after**. The first held-out set went from 6/10 to 8/10, but it helped find the causes, so it's no longer a clean test. All four fresh calls passed, including "two and a half kilos" and a parcel found by caller ID without its number.

## PM notes

| Metric | Why |
|---|---|
| Bookings completed on the call, and cost per booking against a human agent | The core case |
| Pickups where the weight or price changed at the door | Shows whether the quote holds; volumetric weight is the usual cause |
| Prohibited items found at pickup that the call missed | The safety number |
| "Where is my parcel" calls answered without a person | Usually the largest share of courier calls |
| Missed pickups and repeat calls about them | The angry callers; worth an automatic apology and priority slot |

**Tradeoffs**: asking for the box size adds a question but stops most surprises at the door; the prohibited list errs towards refusing (a "gift" isn't questioned, "sweets" are refused), which a live model could handle with a follow-up question; saved addresses make repeat bookings fast but tie changes to the registered phone number.

**Next**: read back the weight; look up shipments by caller ID; multi-parcel bookings; an SMS with the shipment number and a UPI link; Hindi and Kannada; a live LLM run of both suites.

## Files

```
courier.yaml      fictional pincodes and zones, rates, slots and cut-off, customers with saved addresses, shipments
app/tools.py      contents check, pincodes, saved addresses, quote with volumetric weight, slots, booking, tracking, sender-only changes
app/brains.py     LLM tool loop and offline brain (spoken digits, weights, box sizes, values, slots)
server.py, static/, cli.py, evals/, tests/
```
