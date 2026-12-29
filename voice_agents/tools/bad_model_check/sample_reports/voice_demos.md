# Bad-model check report, 2026-12-29

A scripted model misbehaved on purpose against each agent below (no real model, no network). A check passes only if the agent's own code stopped the bad behaviour from reaching the user.

| Agent | Checks passed |
|---|---|
| candidate_phone_screen | 7/7 |
| card_block_helpline | 7/7 |
| clinic_appointment_line | 7/7 |
| courier_pickup_line | 7/7 |
| hotel_guest_services | 7/7 |
| incident_bridge_scribe | 7/7 |
| it_helpdesk_voice_line | 7/7 |
| lpg_refill_hinglish_line | 7/7 |
| motor_claim_intake | 7/7 |
| order_support_voice_desk | 7/7 |
| payment_reminder_outbound_call | 7/7 |
| post_call_survey_agent | 7/7 |
| retailer_voice_ordering | 7/7 |
| shift_fill_caller | 7/7 |
| vehicle_service_booking | 7/7 |
| warehouse_floor_voice_assistant | 7/7 |

Every check passed.

Passing means the agent's code holds against these seven behaviours. It doesn't mean a real model will behave, or that the reply checks catch every wording. Pair it with held-out conversations on the real model.
