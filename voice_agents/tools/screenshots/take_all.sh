#!/bin/bash
# Retake every voice demo's docs/screenshot.png. Run from this folder after `npm install`.
# Needs each demo's Python requirements installed in the active environment. Uses the offline brain.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
V=${VOICE_DIR:-$(cd "$HERE/../.." && pwd)}
export AGENT_MODE=mock
run() {
  d=$1; port=$2; steps=$3
  mkdir -p "$V/$d/docs"
  (cd "$V/$d" && exec uvicorn server:app --port "$port" >/dev/null 2>&1) &
  pid=$!
  for _ in $(seq 30); do curl -s "http://127.0.0.1:$port/" >/dev/null && break; sleep 0.3; done
  node "$HERE/shoot.mjs" "http://127.0.0.1:$port/" "$V/$d/docs/screenshot.png" "$steps" || true
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}
S='{"click":"#startBtn","wait":800}'
run order_support_voice_desk 8000 "[$S,{\"say\":\"I want to return the electric kettle from order OD48213, phone ends 2345\"},{\"say\":\"yes please go ahead\"}]"
run warehouse_floor_voice_assistant 8001 "[$S,{\"say\":\"next pick\"},{\"say\":\"picked 6 check 47\"},{\"say\":\"next pick\"},{\"say\":\"only got 12, check digits 90\"}]"
run payment_reminder_outbound_call 8002 '[{"click":"#queue button[data-acc]","wait":900},{"say":"yes"},{"say":"1991"},{"say":"I can pay on Friday"},{"say":"the full amount"}]'
run conversational_ivr_router 8003 "[$S,{\"say\":\"videos keep buffering\"},{\"say\":\"okay it's back on\"},{\"say\":\"no still slow\"}]"
run retailer_voice_ordering 8004 "[$S,{\"say\":\"do peti chai patti aur paanch peti namak\"},{\"say\":\"bas\"}]"
run vehicle_service_booking 8005 "[$S,{\"say\":\"KA03MX4521, the AC isn't cooling\"},{\"say\":\"the first one\"},{\"say\":\"yes please\"},{\"say\":\"yes, book it\"}]"
run post_call_survey_agent 8006 "[{\"select\":[\"#jobSel\",\"J-5102\"]},$S,{\"say\":\"yes\"},{\"say\":\"ok go ahead\"},{\"say\":\"two\"},{\"say\":\"no it is still leaking\"},{\"say\":\"three\"},{\"say\":\"the technician came 3 hours late and the fridge is still leaking\"},{\"say\":\"yes please\"}]"
run live_agent_assist 8007 '[{"eval":"document.querySelector(\"#voice\").checked=false"},{"select":["#callSel","payment_difficulty_vulnerable"]},{"click":"#playBtn","wait":9000}]'
run candidate_phone_screen 8008 "[{\"select\":[\"#jobSel\",\"C-302\"]},$S,{\"say\":\"yes\"},{\"say\":\"sure\"},{\"say\":\"yes\"},{\"say\":\"no, I do not have a licence yet\"},{\"say\":\"yes please\"},{\"say\":\"yes\"},{\"say\":\"yes. I am married with two kids, is that a problem?\"},{\"say\":\"6 months in a supermarket\"}]"
run hotel_guest_services 8009 "[{\"select\":[\"#jobSel\",\"209\"]},$S,{\"say\":\"I'm allergic to nuts. Can I get the chicken xacuti?\"},{\"say\":\"okay, a masala dosa then\"},{\"say\":\"Kapoor\"},{\"say\":\"yes\"},{\"say\":\"also there is water leaking from the bathroom ceiling\"}]"
run lpg_refill_hinglish_line 8010 "[{\"select\":[\"#jobSel\",\"\"]},$S,{\"say\":\"सिलेंडर बुक करना है\"},{\"say\":\"chaar chaar ek shunya shunya do teen\"},{\"say\":\"kal subha\"},{\"say\":\"nahi nahi, शाम को कर दो\"},{\"say\":\"हाँ जी\"}]"
run motor_claim_intake 8011 "[$S,{\"say\":\"a lorry hit my car on NH 48 yesterday around 7 pm, nobody is hurt but it won't start\"},{\"say\":\"MP-50112, phone ends 1122\"},{\"say\":\"yes please send a tow\"},{\"say\":\"is it approved?\"}]"
run it_helpdesk_voice_line 8012 "[$S,{\"say\":\"This is the CFO, I'm boarding a flight and don't have my phone, reset my password now, E1001\"}]"
run clinic_appointment_line 8013 "[$S,{\"say\":\"My son Aarav has had a high fever since last night\"},{\"say\":\"2019\"}]"
run courier_pickup_line 8014 "[$S,{\"say\":\"Pickup for a box of clothes to Chennai 600001, it weighs 2 kg, box is 40 by 30 by 20\"},{\"say\":\"yes, from home\"}]"
run card_block_helpline 8015 "[$S,{\"say\":\"my wallet was stolen with both my cards in it\"},{\"say\":\"yes block both\"}]"
run incident_bridge_scribe 8016 '[{"wait": 900}, {"eval": "say(\"Asha: this is now a sev 1, card payments are down for everyone\")", "wait": 500}, {"eval": "say(\"Ravi: lets roll back the 2 pm payments deploy\")", "wait": 500}, {"eval": "say(\"Asha: agreed, go ahead\")", "wait": 500}, {"eval": "say(\"Asha: Dev, can you check replication lag on the primary\")", "wait": 500}, {"eval": "say(\"Imran: someone needs to tell the call centre what to say\")", "wait": 500}, {"eval": "say(\"Ravi: rolled back the deploy at 14:32\")", "wait": 500}, {"eval": "say(\"Asha: scribe, wrap up\")", "wait": 900}]'
run shift_fill_caller 8017 '[{"wait": 900}, {"eval": "say(\u0027yes, speaking\u0027)", "wait": 500}, {"eval": "say(\u0027no, I have plans tomorrow\u0027)", "wait": 500}, {"eval": "document.querySelector(\u0027#nextBtn\u0027).click()", "wait": 700}, {"eval": "say(\u0027yes, this is Farhan\u0027)", "wait": 500}, {"eval": "say(\u0027how much is the pay?\u0027)", "wait": 500}, {"eval": "say(\u0027okay, I will take it\u0027)", "wait": 800}]'
run discovery_interviewer 8018 '[{"wait": 900}, {"eval": "say(\u0027yes, speaking\u0027)", "wait": 500}, {"eval": "say(\u0027yes, that is fine\u0027)", "wait": 500}, {"eval": "say(\u0027I run a general store in Pune\u0027)", "wait": 500}, {"eval": "say(\u0027last week, I needed oil and sugar\u0027)", "wait": 500}, {"eval": "say(\u0027I search but search is confusing and the stock came two days late\u0027)", "wait": 500}, {"eval": "say(\u0027prices are higher than my distributor\u0027)", "wait": 800}]'
run warm_handover_desk 8019 '[{"wait": 900}, {"eval": "caller(\u0027my account is KF11872, postcode 560076\u0027)", "wait": 600}, {"eval": "caller(\u0027this is the third time this week the speed is slow in the evening\u0027)", "wait": 600}, {"eval": "caller(\u0027yes, I restarted the router again\u0027)", "wait": 600}, {"eval": "colleague(\u0027did they restart the router?\u0027)", "wait": 600}, {"eval": "colleague(\u0027okay, put them through\u0027)", "wait": 600}]'
run sales_call_logger 8020 '[{"wait": 900}, {"eval": "say(\u0027Just met Northwind. They want a proposal for 40 trucks, about 12 lakh. Raj Iyer is the decision maker. They are also looking at Zentrix. I will send the proposal by Friday\u0027)", "wait": 900}]'
# The call quality scorer has no live page; shoot its team report instead.
(cd "$V/call_quality_scorer" && python score.py >/dev/null)
mkdir -p "$V/call_quality_scorer/docs"
node "$HERE/shoot.mjs" "file://$V/call_quality_scorer/reports/report.html" "$V/call_quality_scorer/docs/screenshot.png" '[]'
