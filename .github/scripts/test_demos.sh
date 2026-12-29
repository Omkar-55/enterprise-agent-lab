#!/usr/bin/env bash
# Tests every demo in one theme folder, each in its own clean environment.
# Usage: .github/scripts/test_demos.sh voice_agents
# A demo is any direct subfolder with a requirements.txt. No API keys are used.
set -uo pipefail

theme="$1"
root="$(pwd)"
work="${RUNNER_TEMP:-$(mktemp -d)}"
summary="${GITHUB_STEP_SUMMARY:-/dev/null}"
failed=()
count=0

{ echo "### $theme"; echo; echo "| Demo | Result | Tests |"; echo "|---|---|---|"; } >> "$summary"

for req in "$theme"/*/requirements.txt; do
  demo="$(dirname "$req")"
  name="$(basename "$demo")"
  log="$work/$name.log"
  count=$((count + 1))
  echo "::group::$demo"
  (
    set -eo pipefail
    cd "$root/$demo"
    uv venv --quiet "$work/venv-$name"
    # shellcheck disable=SC1091
    source "$work/venv-$name/bin/activate"
    uv pip install --quiet -r requirements.txt pytest httpx
    python -m pytest -q
    # Voice demos also ship scripted conversations; the runners default to offline mode.
    if [ -f evals/run_evals.py ]; then python evals/run_evals.py; fi
  ) 2>&1 | tee "$log"
  code="${PIPESTATUS[0]}"
  echo "::endgroup::"
  tests="$(grep -E '[0-9]+ (passed|failed)' "$log" | tail -1 | tr -d '=')"
  if [ "$code" -eq 0 ]; then
    echo "ok    $demo   $tests"
    echo "| $name | passed | $tests |" >> "$summary"
  else
    failed+=("$demo")
    echo "FAIL  $demo   $tests"
    grep -E '^(FAILED|ERROR) ' "$log" | cut -c1-300 | while read -r line; do echo "::error title=$name::$line"; done
    echo "::error title=$name::$demo failed (exit code $code)"
    echo "| $name | **failed** | $tests |" >> "$summary"
  fi
done

echo
echo "$((count - ${#failed[@]})) of $count demos passed"
[ "$count" -gt 0 ] && [ "${#failed[@]}" -eq 0 ]
