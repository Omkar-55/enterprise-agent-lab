#!/bin/bash
# Re-record docs/demo.gif for the featured demos. Run from this folder after `npm install`;
# needs Pillow and each demo's requirements in the active Python environment.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
G=$(cd "$HERE/../../../.." && pwd)
rec() {
  d=$1; port=$2; steps=$3
  (cd "$G/$d" && uvicorn app:app --port "$port" >/dev/null 2>&1 &)
  sleep 3
  rm -rf "/tmp/frames_$port"
  node "$HERE/record.mjs" "$port" "/tmp/frames_$port" "$steps"
  pkill -f "port $port" || true
  python "$HERE/make_gif.py" "/tmp/frames_$port" "$G/$d/docs/demo.gif"
}
rec incident_war_room_agent 8108 '[{"say":"Show alerts","wait":1500},{"click":"[data-component-id=\"c_declare\"] button","nth":0,"wait":2000},{"tab":"Runbook"},{"type":"[data-component-id=\"rb_confirm\"] input","value":"ROLLBACK payments-gateway"},{"click":"[data-component-id=\"rb_btn\"] button","wait":2000},{"say":"Advance the clock","wait":1500},{"tab":"Status page"},{"click":"[data-component-id=\"sp_regen\"] button","wait":1500,"show":".msg.surface:last-of-type"}]'
rec workspace_composer_agent 8106 '[{"say":"Give me a screen for the escalation desk: open escalations I can assign, today'"'"'s KPIs, and a way to page on-call.","wait":3500,"surface":-2},{"scroll":"surface","surface":-1,"hold":3000},{"say":"Show today'"'"'s orders by hour as a chart with the headline numbers.","wait":3500,"surface":-2}]'
rec procurement_quote_agent 8109 '[{"say":"Compare the quotes for the laptop RFQ","wait":2000},{"tab":"Checks per vendor"},{"tab":"Weights"},{"type":"[data-component-id^=\"w_\"] input[type=range]","value":"60"},{"click":"[data-component-id=\"w_btn\"] button","wait":1800},{"tab":"Award"},{"type":"[data-component-id=\"a_just\"] textarea, [data-component-id=\"a_just\"] input","value":"Lowest landed cost with a 3-year onsite warranty and the fastest delivery."},{"click":"[data-component-id=\"a_btn\"] button","wait":1800}]'
rec bank_reconciliation_agent 8121 '[{"say":"Start the reconciliation","wait":900,"hold":1500},{"eval":"new Promise(r=>setTimeout(r,700)).then(()=>document.querySelector('"'"'.msg.surface'"'"').scrollIntoView({block:'"'"'start'"'"'}))","wait":200,"hold":1500},{"click":"[data-component-id=\"c_pause\"] button","wait":2000,"show":".msg.surface"},{"say":"Allow up to ₹50 short as bank charges","wait":1200,"surface":0,"hold":2200},{"say":"ACME PVT LTD is Acme Private Limited","wait":1200,"surface":0,"hold":2200},{"say":"Skip the salary lines, payroll is done separately","wait":1200,"surface":0,"hold":2200},{"click":"[data-component-id=\"c_resume\"] button","wait":1500,"show":".msg.surface"},{"eval":"new Promise(r=>setTimeout(r,1500)).then(()=>document.querySelector('"'"'.msg.surface'"'"').scrollIntoView({block:'"'"'start'"'"'}))","wait":200,"hold":1800},{"eval":"new Promise(r=>setTimeout(r,2000)).then(()=>document.querySelector('"'"'.msg.surface'"'"').scrollIntoView({block:'"'"'start'"'"'}))","wait":200,"hold":1800},{"eval":"new Promise(r=>setTimeout(r,5000)).then(()=>document.querySelector('"'"'.msg.surface'"'"').scrollIntoView({block:'"'"'start'"'"'}))","wait":200,"hold":3500},{"tab":"Exceptions","wait":800,"hold":3000},{"tab":"Journal","wait":800,"hold":2500}]'
