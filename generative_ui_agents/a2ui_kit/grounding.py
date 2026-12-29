"""Is a number the model gave actually in what the person wrote?

Readers use this so a model can't put a figure on screen that nobody said: an income, an amount, a count.
Numbers are read with Indian and international units (5 lakh, 1.2L, 2 crore, 38k, 1.5 million) and with
commas in either grouping (38,000 or 3,80,000).
"""

from __future__ import annotations

import re

UNITS = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5, "crore": 1e7, "crores": 1e7, "cr": 1e7,
         "k": 1e3, "thousand": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6}
NUM = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|cr|thousand|million|mn|k|l|m)?\b", re.I)


def numbers_in(text: str) -> list[float]:
    out = []
    for m in NUM.finditer(text or ""):
        try:
            v = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        unit = (m.group(2) or "").lower()
        out.append(v * UNITS.get(unit, 1))
        if unit:
            out.append(v)  # "5 lakh" also says 5
    return out


def grounded(value: float, text: str, scales: tuple[float, ...] = (1,)) -> bool:
    """True if `value` (times any of `scales`, e.g. 12 for a yearly figure given monthly) is a number in `text`."""
    if not value:
        return True  # zero means "not stated", which needs no support
    nums = numbers_in(text)
    return any(abs(value * s - n) <= max(1.0, 0.01 * n) for n in nums for s in scales)
