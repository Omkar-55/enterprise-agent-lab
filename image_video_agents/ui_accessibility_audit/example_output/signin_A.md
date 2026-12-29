# Accessibility audit · signin_A.png

**10 WCAG failures · 2 warnings** · 9 elements · scale 2x

<img src="signin_A_annotated.png" width="390">

| # | Severity | WCAG 2.2 | Issue | Fix |
|---|---|---|---|---|
| 2 | fail | 2.5.8 Target Size (Minimum) | button "button" is 20x20 pt; needs at least 24 pt | make the tap area at least 44x44 pt |
| 2 | warn | 4.1.2 Name, Role, Value | icon-only button has no visible name | check it has an accessible name in code (e.g. aria-label or contentDescription) |
| 3 | fail | 1.4.11 Non-text Contrast | input "e.g. 1029384756" border is #CDCDCD on #FFFFFF: 1.59:1, needs 3:1 | use #939393 (3.05:1) |
| 3 | fail | 3.3.2 Labels or Instructions | input "e.g. 1029384756" has only placeholder text, which disappears when typing | add a visible label above the field |
| 4 | fail | 1.4.3 Contrast (Minimum) | "e.g. 1029384756" is #AFAFAF on #FFFFFF: 2.19:1, needs 4.5:1 | use #757575 (4.59:1) |
| 5 | fail | 3.3.2 Labels or Instructions | input "Password" has only placeholder text, which disappears when typing | add a visible label above the field |
| 5 | fail | 1.4.1 Use of Color | input "Password" shows its state only by colour | add a text message and an icon next to the field |
| 6 | fail | 1.4.3 Contrast (Minimum) | "Password" is #AFAFAF on #FFFFFF: 2.19:1, needs 4.5:1 | use #757575 (4.59:1) |
| 7 | fail | 1.4.3 Contrast (Minimum) | "Forgot password?" is #96B9EB on #FFFFFF: 2.01:1, needs 4.5:1 | use #607696 (4.61:1) |
| 7 | fail | 2.5.8 Target Size (Minimum) | link "Forgot password?" is 102x20 pt; needs at least 24 pt | make the tap area at least 44x44 pt |
| 8 | warn | Platform guideline (44 pt iOS / 48 dp Android) | button "Sign in" is 350x38 pt; iOS and Android ask for 44 pt | pad the tap area to 44 pt |
| 9 | fail | 1.4.3 Contrast (Minimum) | "Need help? Call 1800 000 0000" is #B9B9B9 on #FFFFFF: 1.96:1, needs 4.5:1 | use #767676 (4.52:1) |

<sub>model `mock` · est. cost $0.0015</sub>
