"""Rule checks on generated and source copy. The model writes; these gate."""
from __future__ import annotations

import re

from .image_checks import Issue


def banned_hits(text: str, banned: list[str]) -> list[str]:
    t = text.lower()
    hits = []
    for b in banned:
        pattern = re.escape(b.lower())
        if b[0].isalnum():
            pattern = r"\b" + pattern
        if re.search(pattern, t):
            hits.append(b)
    return hits


def check_copy(alt_text: str, seo_title: str, bullets: list[str], brand: str, rules: dict) -> list[Issue]:
    issues: list[Issue] = []
    if len(alt_text) > rules["alt_text_max_chars"]:
        issues.append(Issue("ALT_TOO_LONG", f"Alt text {len(alt_text)} chars > {rules['alt_text_max_chars']}"))
    if alt_text.lower().startswith(("image of", "picture of", "photo of")):
        issues.append(Issue("ALT_REDUNDANT_PREFIX", "Alt text should not start with 'image of'"))
    if len(seo_title) > rules["title_max_chars"]:
        issues.append(Issue("TITLE_TOO_LONG", f"Title {len(seo_title)} chars > {rules['title_max_chars']}"))
    if brand and brand.lower() not in seo_title.lower():
        issues.append(Issue("TITLE_NO_BRAND", "Generated title does not include the brand"))
    for field_name, text in [("title", seo_title), ("alt text", alt_text), ("bullets", " ".join(bullets))]:
        hits = banned_hits(text, rules["banned_claims"])
        if hits:
            issues.append(Issue("BANNED_CLAIM", f"Generated {field_name} uses banned claim(s): {hits}"))
    if len(bullets) < rules["bullets"]:
        issues.append(Issue("TOO_FEW_BULLETS", f"{len(bullets)} bullets < {rules['bullets']}"))
    return issues
