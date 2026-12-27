"""URL policy for the SDK's `navigate` check.

The driver also enforces the same allow-list on every network request; this function is the
first line, run by the SDK before the driver ever sees the URL.
"""

from __future__ import annotations

import re
from urllib.parse import urlsplit

from anthropic.tools import ToolError
from anthropic.tools.browser import BetaURLContext

_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)


def make_url_policy(allowed_origins: list[str]):
    allowed = {o.rstrip("/") for o in allowed_origins}

    def url_policy(context: BetaURLContext, url: str) -> None:
        if url.lower() == "about:blank":
            return
        candidate = url if _SCHEME.match(url) else f"https://{url}"
        try:
            parts = urlsplit(candidate.replace("\\", "/"))
        except ValueError:
            raise ToolError("blocked: that URL could not be parsed") from None
        origin = f"{parts.scheme}://{parts.netloc}"
        if parts.scheme not in ("http", "https") or origin not in allowed:
            raise ToolError("blocked: this agent may only open the application it was assigned to")

    return url_policy
