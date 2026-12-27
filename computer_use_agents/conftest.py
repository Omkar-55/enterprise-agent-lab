"""Shared pytest fixtures: a real headless Chromium when one is available, else browser tests are skipped."""

from __future__ import annotations

import os

import pytest


def _browser_available() -> str | None:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            exe = os.environ.get("CHROMIUM_EXECUTABLE") or None
            b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"] if exe else [])
            b.close()
        return None
    except Exception as exc:  # pragma: no cover - depends on the machine
        return f"no Chromium available ({exc.__class__.__name__}); run `playwright install chromium`"


_REASON = _browser_available()
needs_browser = pytest.mark.skipif(_REASON is not None, reason=_REASON or "")


@pytest.fixture
def chromium_path() -> str | None:
    return os.environ.get("CHROMIUM_EXECUTABLE") or None
