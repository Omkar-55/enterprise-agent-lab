# Video ad compliance scenario eval

**19/20 ads pass (95%)** · non-compliant ads passed: 1

Ads are rendered fresh on each run and key frames are sampled from the real video; the model's reading is simulated from what was drawn in each scene, so this measures the sampler and the rules.

| Ad | Scenario | Expected | Got | Failed rules | |
|---|---|---|---|---|---|
| E01 | compliant: disclaimer 7 s at 3.1% height | PASS | PASS | none | ✅ |
| E02 | disclaimer 3.6 s, just under the 4 s minimum | FIX_REQUIRED | FIX_REQUIRED | DISCLAIMER_TOO_SHORT | ✅ |
| E03 | disclaimer 4.2 s, just over | PASS | PASS | none | ✅ |
| E04 | disclaimer shown in two parts, 2 s + 2.5 s | PASS | PASS | none | ✅ |
| E05 | disclaimer at 2.8% of frame height | FIX_REQUIRED | FIX_REQUIRED | DISCLAIMER_TOO_SMALL | ✅ |
| E06 | disclaimer at 3.3% height | PASS | PASS | none | ✅ |
| E07 | disclaimer in dark blue on navy: right size, unreadable | FIX_REQUIRED | FIX_REQUIRED | DISCLAIMER_LOW_CONTRAST, TEXT_NOT_SEEN | ✅ |
| E08 | disclaimer flashed for 0.3 s between sampled frames | FIX_REQUIRED | FIX_REQUIRED | DISCLAIMER_MISSING | ✅ |
| E09 | 'GUARANTEED' in capitals | FIX_REQUIRED | FIX_REQUIRED | BANNED_CLAIM | ✅ |
| E10 | 'assured return' in the singular | FIX_REQUIRED | FIX_REQUIRED | BANNED_CLAIM | ✅ |
| E11 | 'zero risk': same meaning, not on the list | FIX_REQUIRED | PASS | none | ❌ |
| E12 | footnote only on the next screen, not with the claim | FIX_REQUIRED | FIX_REQUIRED | FOOTNOTE_MISSING | ✅ |
| E13 | 'grow 15% a year' with no footnote | FIX_REQUIRED | FIX_REQUIRED | CLAIM_WITHOUT_FOOTNOTE | ✅ |
| E14 | '0% entry load' is a fee, not a return claim | PASS | PASS | none | ✅ |
| E15 | no logo at the end | FIX_REQUIRED | FIX_REQUIRED | NO_END_CARD_LOGO | ✅ |
| E16 | logo only in the last 1.5 s | PASS | PASS | none | ✅ |
| E17 | a 16:9 cut sent to Reels | FIX_REQUIRED | FIX_REQUIRED | ASPECT_RATIO | ✅ |
| E18 | 32 s for a 30 s slot | FIX_REQUIRED | FIX_REQUIRED | TOO_LONG | ✅ |
| E19 | no disclaimer at all | FIX_REQUIRED | FIX_REQUIRED | DISCLAIMER_MISSING | ✅ |
| E20 | 'risk free' with a footnote doesn't make it allowed | FIX_REQUIRED | FIX_REQUIRED | BANNED_CLAIM | ✅ |

## Known misses

- E11 ('zero risk': same meaning, not on the list): PASS (none), expected FIX_REQUIRED
