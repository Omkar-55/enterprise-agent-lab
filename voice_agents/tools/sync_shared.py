"""Copy shared/voicekit.py into each demo that uses it, so every demo folder still runs on its own.

    python tools/sync_shared.py           # copy
    python tools/sync_shared.py --check   # fail if any copy differs from the shared file
"""

from __future__ import annotations

import sys
from pathlib import Path

VOICE = Path(__file__).resolve().parents[1]
DEMOS = ["order_support_voice_desk", "payment_reminder_outbound_call", "lpg_refill_hinglish_line", "motor_claim_intake",
         "it_helpdesk_voice_line", "clinic_appointment_line", "courier_pickup_line", "card_block_helpline", "hotel_guest_services", "incident_bridge_scribe"]
HEADER = "# Copied from voice_agents/shared/voicekit.py by tools/sync_shared.py. Edit the shared file, then run that script.\n"


def main() -> None:
    src = HEADER + (VOICE / "shared" / "voicekit.py").read_text()
    stale = []
    for d in DEMOS:
        dst = VOICE / d / "app" / "voicekit.py"
        if "--check" in sys.argv:
            if not dst.exists() or dst.read_text() != src:
                stale.append(d)
        else:
            dst.write_text(src)
    if stale:
        sys.exit("out of date: " + ", ".join(stale))
    print("voicekit in sync" if "--check" in sys.argv else f"copied voicekit into {len(DEMOS)} demos")


if __name__ == "__main__":
    main()
