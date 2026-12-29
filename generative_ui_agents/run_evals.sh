#!/bin/bash
# Run every scenario eval in this theme with one command.
#
#   ./run_evals.sh            rules only, no key needed
#   ./run_evals.sh --compare  rules and the model side by side, for the evals that have a model path
#
# For --compare, put OPENROUTER_API_KEY or DEEPSEEK_API_KEY in a .env file in this folder
# (it is copied into each demo for the run and removed afterwards; see .env.example in any demo).
# Needs each demo's requirements installed (they share the same few packages).
set -e
cd "$(dirname "$0")"
MODE=${1:-}
cleanup() { for d in */; do [ -f "$d/.env.from_run_evals" ] && rm -f "$d/.env" "$d/.env.from_run_evals"; done; true; }
trap cleanup EXIT
if [ "$MODE" = "--compare" ]; then
  [ -f .env ] || { echo "Put your key in generative_ui_agents/.env first."; exit 1; }
  for d in */; do
    if [ -f "$d/.env.example" ] && [ ! -f "$d/.env" ]; then cp .env "$d/.env"; touch "$d/.env.from_run_evals"; fi
  done
fi
run() {
  dir=$1; script=$2; model=$3
  echo; echo "=== $dir ($script) ==="
  if [ "$MODE" = "--compare" ] && [ "$model" = "yes" ]; then
    (cd "$dir" && python "$script" --compare)
  else
    (cd "$dir" && python "$script")
  fi
}
run workspace_composer_agent eval_guardrails.py no
run incident_war_room_agent eval_scenarios.py no
run procurement_quote_agent eval_extraction.py yes
run fraud_case_review_agent eval_scorecard.py no
run refund_approval_agent eval_triage.py yes
run contract_review_agent eval_clauses.py yes
run deal_desk_agent eval_intake.py yes
run claims_intake_agent eval_intake.py yes
run bank_reconciliation_agent eval_matching.py yes
run vendor_due_diligence_agent eval_assessment.py yes
run roadmap_planner_agent eval_changes.py yes
run experiment_readout_agent eval_questions.py yes
run policy_answer_agent eval_answers.py yes
