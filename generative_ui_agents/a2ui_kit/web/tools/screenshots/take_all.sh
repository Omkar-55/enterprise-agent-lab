#!/bin/bash
# Retake every demo's docs/screenshot.png. Run from this folder after `npm install`.
# Needs each demo's Python requirements installed in the active environment.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
G=$(cd "$HERE/../../../.." && pwd)
run() {
  d=$1; port=$2; steps=$3
  mkdir -p "$G/$d/docs"
  (cd "$G/$d" && uvicorn app:app --port "$port" >/dev/null 2>&1 &)
  sleep 3
  node "$HERE/shoot.mjs" "$port" "$G/$d/docs/screenshot.png" "$steps"
  pkill -f "port $port" || true
  sleep 1
}
run claims_intake_agent 8101 '[{"say":"Someone rear-ended my car at Silk Board junction yesterday evening. Bumper and tail light are broken, no one was hurt. Policy MTR-2291-4410, car KA05MN4821. Repair estimate around Rs 38,000.","wait":2000}]'
run sales_insights_agent 8102 '[{"say":"How did revenue do by region last quarter?","wait":5000}]'
run refund_approval_agent 8103 '[{"say":"Show the queue","wait":1500},{"click":"[data-component-id=\"item_btn\"] button","nth":3,"wait":2000}]'
run loan_offer_agent 8104 '[{"say":"I need a personal loan of 5 lakh for my sister'"'"'s wedding. I earn 1.2L a month and pay a 15k EMI on my car. 3 years.","wait":3000}]'
run mcp_apps_vs_a2ui 8105 '[{"page":1},{"eval":"document.querySelector(\"#lookup button.go\").click()","wait":4000}]'
run workspace_composer_agent 8106 '[{"say":"Give me a screen for the escalation desk: open escalations I can assign, today'"'"'s KPIs, and a way to page on-call.","wait":4000},{"pick":-2,"wait":100}]'
run service_request_agent 8107 '[{"say":"I need Salesforce pipeline editor access for the Q1 forecast review","wait":1500},{"click":"[data-component-id=\"submit\"] button","wait":2000}]'
run incident_war_room_agent 8108 '[{"say":"Show alerts","wait":1500},{"click":"[data-component-id=\"c_declare\"] button","nth":0,"wait":2000}]'
run procurement_quote_agent 8109 '[{"say":"Compare the quotes for the laptop RFQ","wait":2000}]'
run shift_roster_agent 8110 '[{"say":"Build next week'"'"'s roster","wait":2000}]'
run deal_desk_agent 8111 '[{"say":"Northwind Foods wants 6 sites, 180 users, analytics and premium support, 1 year, and 25% off. They have a quote from Stackly.","wait":2000},{"tab":"Options","wait":800}]'
run contract_review_agent 8112 '[{"say":"Review the contract against our playbook","wait":2000}]'
run replenishment_planner_agent 8113 '[{"say":"Plan next week","wait":2000}]'
run media_mix_planner_agent 8114 '[{"say":"Plan ₹50 lakh for the Diwali launch of our millet snack in South India. Goal is trial among 25 to 40 year olds, 6 weeks.","wait":3000}]'
run onboarding_plan_agent 8115 '[{"say":"Ananya joins as a software engineer in Pune on 6 Jan","wait":2500}]'
run fraud_case_review_agent 8116 '[{"say":"Show the alert queue","wait":1500},{"click":"[data-component-id=\"q_btn\"] button","nth":0,"wait":1500},{"tab":"Why this score","wait":800}]'
run travel_request_agent 8117 '[{"say":"Mumbai 12-14 Jan for a client workshop, morning flights","wait":2000},{"click":"[data-component-id=\"o_pick\"] button","nth":1,"wait":1500}]'
run field_service_dispatch_agent 8118 '[{"say":"Plan today","wait":1500},{"say":"Ravi is off sick today","wait":1500},{"say":"New P0 at 10:15: lift stuck at Prestige Tower, Hebbal, two people inside","wait":1500},{"click":"[data-component-id=\"j_next\"] button","nth":0,"wait":1500}]'
run access_review_agent 8119 '[{"say":"Start the review","wait":2000}]'
run quality_deviation_agent 8120 '[{"say":"Torque failures on line 3 brackets, 14 of 200 checked","wait":2000},{"click":"[data-component-id=\"b_sort\"] button","nth":0,"wait":1500}]'
run bank_reconciliation_agent 8121 '[{"say":"Start the reconciliation","wait":2600},{"click":"[data-component-id=\"c_pause\"] button","wait":2500},{"say":"Allow up to ₹50 short as bank charges","wait":1500}]'
run vendor_due_diligence_agent 8122 '[{"say":"Run due diligence on Kestrel Analytics","wait":900},{"eval":"new Promise(r=>setTimeout(r,6500)).then(()=>document.querySelector('"'"'.msg.surface'"'"').scrollIntoView({block:'"'"'start'"'"'}))","wait":200,"hold":1000}]'
run roadmap_planner_agent 8123 '[{"say":"Plan next quarter","wait":1500},{"tab":"Not this quarter","wait":500},{"click":"[data-component-id=\"o_btn\"] button","nth":3,"wait":1500},{"tab":"Changes","wait":600}]'
run experiment_readout_agent 8124 '[{"say":"Read out the checkout test","wait":1500},{"tab":"Guardrails","wait":600}]'
run privacy_request_agent 8125 '[{"say":"Open Priya'"'"'s access request","wait":1500},{"tab":"Redactions","wait":600}]'
run policy_answer_agent 8126 '[{"say":"What'"'"'s the hotel limit in Pune? I'"'"'m looking at one for ₹9,000 a night","wait":2000}]'
