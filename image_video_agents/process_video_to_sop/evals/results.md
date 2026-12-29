# Process video → SOP scenario eval

**8/9 scenarios pass (89%)** · recordings with a leaked account number: 1

Recordings are rendered fresh on each run. Redaction runs the real pipeline on scripted model steps; coverage runs the real key-frame sampler. No model is called.

| Case | Checks | Scenario | Result | |
|---|---|---|---|---|
| P1 | redaction | model flags the account on two steps, as on the sample | no account number visible | ✅ |
| P2 | redaction | model flags it once and forgets it on every later screen | no account number visible | ✅ |
| P3 | redaction | page scrolled 60 px after the first flag: the number moves | no account number visible | ✅ |
| P4 | redaction | model says 'sensitive' with no box, then says nothing | no account number visible; withheld step(s) 2, 3, 4, 5, 6, 7 | ✅ |
| P5 | redaction | model never flags the account at all | leaked on step(s) 2, 3, 4, 5, 6, 7 | ❌ |
| C1 | frame coverage | the sample's pace | every screen kept; 16 frames (budget 16) | ✅ |
| C2 | frame coverage | fast user: screens of 1-1.4 s and a 0.6 s dialog | every screen kept; 8 frames (budget 14) | ✅ |
| C3 | frame coverage | cursor wanders on one screen for 12 s | every screen kept; 6 frames (budget 8) | ✅ |
| C4 | frame coverage | comment typed slowly over 9 s | every screen kept; 12 frames (budget 12) | ✅ |

## Known misses

- P5 (model never flags the account at all): leaked on step(s) 2, 3, 4, 5, 6, 7
