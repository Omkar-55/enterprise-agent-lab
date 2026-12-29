"""Copy the shared files into each demo that uses them, so every demo folder still runs on its own.

    python tools/sync_shared.py           # copy
    python tools/sync_shared.py --check   # fail if any copy differs from the shared file

- shared/voicekit.py            -> app/voicekit.py   speech clean-up for the offline brains
- shared/guard.py               -> app/guard.py      last check on the model's reply (every LLM brain)
- shared/bad_model_harness.py   -> tests/            a scripted fake model that misbehaves (every LLM brain)
"""

from __future__ import annotations

import sys
from pathlib import Path

VOICE = Path(__file__).resolve().parents[1]
DEMOS = ["order_support_voice_desk", "payment_reminder_outbound_call", "lpg_refill_hinglish_line", "motor_claim_intake",
         "it_helpdesk_voice_line", "clinic_appointment_line", "courier_pickup_line", "card_block_helpline", "hotel_guest_services", "incident_bridge_scribe", "shift_fill_caller", "discovery_interviewer", "warm_handover_desk", "sales_call_logger"]
LLM_DEMOS = DEMOS + ["candidate_phone_screen", "post_call_survey_agent", "retailer_voice_ordering", "vehicle_service_booking",
                     "warehouse_floor_voice_assistant"]
COPIES = [("voicekit.py", DEMOS, "app"), ("guard.py", LLM_DEMOS, "app"), ("bad_model_harness.py", LLM_DEMOS, "tests")]


def main() -> None:
    stale, n = [], 0
    for name, demos, sub in COPIES:
        src = f"# Copied from voice_agents/shared/{name} by tools/sync_shared.py. Edit the shared file, then run that script.\n" + \
              (VOICE / "shared" / name).read_text()
        for d in demos:
            if not (VOICE / d).is_dir():      # a demo that isn't in this checkout yet
                continue
            dst = VOICE / d / sub / name
            if "--check" in sys.argv:
                if not dst.exists() or dst.read_text() != src:
                    stale.append(f"{d}/{sub}/{name}")
            else:
                dst.write_text(src)
                n += 1
    if stale:
        sys.exit("out of date: " + ", ".join(stale))
    print("shared files in sync" if "--check" in sys.argv else f"copied {n} shared files")


if __name__ == "__main__":
    main()
