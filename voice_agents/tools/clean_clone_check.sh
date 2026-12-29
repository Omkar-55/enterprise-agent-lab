#!/bin/bash
# Run every voice demo's quick start from a fresh clone, offline, to catch anything that only works on the machine
# that built it (a file that isn't committed, a stale result file a README points at, a missing requirement).
#
#   bash voice_agents/tools/clean_clone_check.sh                 # clones the public repo into a temp folder
#   bash voice_agents/tools/clean_clone_check.sh /path/to/clone  # or checks an existing clone
#
# Uses the Python environment that's active; it doesn't install anything.
set -u
CLONE=${1:-$(mktemp -d)/enterprise-agent-lab}
[ -d "$CLONE/voice_agents" ] || git clone -q https://github.com/Omkar-55/enterprise-agent-lab "$CLONE"
cd "$CLONE/voice_agents" || exit 2
export AGENT_MODE=mock
unset OPENROUTER_API_KEY DEEPSEEK_API_KEY
bad=0
for d in */; do
  d=${d%/}; [ -f "$d/requirements.txt" ] || continue
  cd "$d"
  t=$(timeout 300 python -m pytest -q 2>&1 | tail -1); [[ "$t" == *failed* || "$t" == *error* ]] && bad=1
  e="-"; if [ -f evals/run_evals.py ]; then timeout 300 python evals/run_evals.py >/dev/null 2>&1; e="exit $?"; [ "$e" != "exit 0" ] && bad=1; fi
  port=$(grep -oE "uvicorn server:app --port [0-9]+" README.md | head -1 | awk '{print $4}')
  s="-"
  if [ -f server.py ] && [ -n "$port" ]; then
    (exec uvicorn server:app --port "$port" >/dev/null 2>&1) & pid=$!
    for _ in $(seq 40); do curl -s -o /dev/null "http://127.0.0.1:$port/" && break; sleep 0.25; done
    code=$(curl -s -o /dev/null -w "%{http_code}" "http://127.0.0.1:$port/"); s="page $code"; [ "$code" != 200 ] && bad=1
    kill $pid 2>/dev/null; wait $pid 2>/dev/null
  fi
  echo "$d | tests: $t | scripted evals: $e | server: $s"
  cd ..
done
python tools/sync_shared.py --check || bad=1
python tools/run_policy_check.py | grep correct
python tools/bad_model_check/check.py --all >/dev/null && echo "bad-model check: all demos 7/7" || { echo "bad-model check: failures"; bad=1; }
python tools/change_of_mind_check.py | tail -1
(cd call_quality_scorer && python -m app.convert ../order_support_voice_desk/evals/results_mock_core.json samples/from_demos >/dev/null && python score.py samples/from_demos | tail -1) || bad=1
untracked=$(cd .. && git status --short | grep -v "^??.*\.venv" )
[ -n "$untracked" ] && { echo "files changed or left untracked by the run:"; echo "$untracked"; bad=1; }
exit $bad
