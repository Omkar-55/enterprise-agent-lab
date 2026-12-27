"""Colour-name families an adjuster would treat as the same paint."""
FAMILIES = [
    {"white", "off-white", "pearl", "ivory", "cream"},
    {"grey", "gray", "silver", "graphite", "gunmetal", "charcoal"},
    {"black", "jet black", "charcoal"},
    {"red", "maroon", "wine", "burgundy", "crimson"},
    {"blue", "navy", "dark blue", "sky blue"},
    {"green", "olive", "dark green"},
    {"brown", "bronze", "beige", "gold", "champagne"},
]


def same_color(a: str, b: str) -> bool:
    a, b = a.lower().strip(), b.lower().strip()
    if a == b or a in b or b in a:
        return True
    return any(a in f and b in f for f in FAMILIES)
