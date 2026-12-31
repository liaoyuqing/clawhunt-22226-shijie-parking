"""Pytest fixtures for the independent review verifier.

Each test gets a fresh application copy, a fresh seeded data directory and a
fresh in-process gateway double.  Tests never share mutable state.
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from support import (  # noqa: E402
    Sandbox,
    blackbox_root_from_env,
    python_from_env,
    runs_root_from_env,
    target_from_env,
)


@pytest.fixture(scope="session")
def session_meta():
    return {
        "target": target_from_env(),
        "python": python_from_env(),
        "blackbox": str(blackbox_root_from_env()),
        "runs": str(runs_root_from_env()),
    }


@pytest.fixture(scope="session", autouse=True)
def _cleanup_runs_root(session_meta):
    yield
    runs = Path(session_meta["runs"])
    if runs.exists() and os.environ.get("IR_KEEP", "") in ("", "0", "false"):
        import shutil
        shutil.rmtree(runs, ignore_errors=True)


@pytest.fixture()
def app(request):
    """Fresh blackbox application + gateway double per test."""
    target = target_from_env()
    run_dir = runs_root_from_env() / "tmp" / ("%s_%s_%s" % (
        target, request.node.name[:40].replace("/", "_"), uuid.uuid4().hex[:8]))
    sandbox = Sandbox(
        target=target, run_dir=run_dir,
        python_exe=python_from_env(), blackbox_root=blackbox_root_from_env(),
    )
    try:
        sandbox.start()
        yield sandbox
    finally:
        try:
            sandbox.stop()
        except Exception:
            pass


@pytest.fixture(scope="session")
def playwright_browser(session_meta):
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch()
    except Exception:
        pw.stop()
        raise
    yield browser
    try:
        browser.close()
    finally:
        pw.stop()


@pytest.fixture()
def browser_page(playwright_browser, app):
    context = playwright_browser.new_context(accept_downloads=True)
    page = context.new_page()
    page.set_default_timeout(20000)
    yield page
    try:
        context.close()
    except Exception:
        pass
