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


def test_read_page_survives_dom_clobbering(chromium_path):
    """A form with fields named "title" and "id" makes form.title / form.id return elements, not strings."""
    from conftest import _REASON

    if _REASON:
        import pytest

        pytest.skip(_REASON)
    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse, PlainTextResponse

    from cua_kit.driver import PlaywrightBrowser
    from cua_kit.scripted import ScriptedPlanner
    from cua_kit.server import serve

    app = FastAPI()
    app.get("/healthz", response_class=PlainTextResponse)(lambda: "ok")
    app.get("/", response_class=HTMLResponse)(lambda: '<form method="post"><label for="t">Job title</label><input id="t" name="title">'
                                                     '<input name="id" value="7"><button>Save</button></form>')
    with serve(app) as base, PlaywrightBrowser(allowed_origins=[base], executable_path=chromium_path) as b:
        bot = ScriptedPlanner(b)
        bot.must("navigate", url=base + "/")
        page = bot.must("read_page", filter="all")
        assert 'textbox "Job title"' in page and 'button "Save"' in page
