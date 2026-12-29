"""Turn the eval transcripts written by the other voice demos into QA transcripts.

    python -m app.convert ../order_support_voice_desk/evals/results_mock.json samples/from_demos/

So the voice agents in this repo can be QA'd with the same rubric as human agents.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

_VERIFY_TOOLS = {"verify_customer", "verify_identity"}


def convert(results: dict) -> list[dict]:
    out = []
    for scn in results.get("scenarios", []):
        tr = scn.get("transcript")
        if not tr:
            continue
        turns = []
        for step in tr:
            if "agent_opening" in step:
                turns.append({"speaker": "agent", "text": step["agent_opening"]})
                continue
            who = step.get("caller") or step.get("customer") or step.get("worker")
            if who:
                turns.append({"speaker": "customer", "text": who})
            agent = step.get("agent") or step.get("assistant")
            events = [{"type": "verified"} for t in step.get("tools", []) if t in _VERIFY_TOOLS]
            if agent:
                turns.append({"speaker": "agent", "text": agent, **({"events": events} if events else {})})
        if turns and turns[0]["speaker"] != "agent":
            # the demos' fixed greeting isn't in their transcripts; add it so the opening rule is fair
            turns.insert(0, {"speaker": "agent", "text": "Thanks for calling ShopSphere support, this call may be recorded. How can I help you today?"})
        out.append({"call_id": scn["id"].split("/")[-1], "channel": "ai_agent", "source": results.get("mode", "demo"), "turns": turns})
    return out


def main() -> None:
    src, dest = Path(sys.argv[1]), Path(sys.argv[2])
    dest.mkdir(parents=True, exist_ok=True)
    calls = convert(json.loads(src.read_text()))
    for c in calls:
        (dest / f"{c['call_id']}.json").write_text(json.dumps(c, indent=2))
    print(f"wrote {len(calls)} transcripts to {dest}")


if __name__ == "__main__":
    main()
