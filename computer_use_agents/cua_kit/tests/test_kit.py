import pytest
from anthropic.tools import ToolError
from anthropic.tools.browser import BetaURLContext

from cua_kit.policies import make_url_policy
from cua_kit.driver import _playwright_key


def test_url_policy_allows_only_the_assigned_app():
    policy = make_url_policy(["http://127.0.0.1:8601"])
    ctx = BetaURLContext(member="navigate")
    policy(ctx, "http://127.0.0.1:8601/invoices/new")
    policy(ctx, "about:blank")
    for bad in [
        "https://example.com",
        "http://127.0.0.1:9999/admin",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "http://127.0.0.1:8601@evil.example.com/",
    ]:
        with pytest.raises(ToolError):
            policy(ctx, bad)


def test_key_chords_map_to_playwright_names():
    assert _playwright_key("ctrl+a") == "Control+a"
    assert _playwright_key("Enter") == "Enter"
    assert _playwright_key("cmd+shift+k") == "Meta+Shift+k"
