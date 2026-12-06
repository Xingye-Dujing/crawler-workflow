"""Real Chrome: the AI browser launches, answers a page script, and produces a PNG.

The offline cases drive a fake driver, so they prove the decisions and not the assembly. This one
proves the half only a machine can: the visitor builds the SAME Chrome a crawl does (component source,
driver, headless mask, images enabled), the driver answers, and a screenshot is a real image. It reads
nothing on the network — the guard refuses this machine's own addresses, so the page here is the
browser's own blank tab, which is exactly enough to prove the pipeline.

A machine without Chrome skips; ``CRAWLER_REQUIRE_BROWSER=1`` turns that skip into a failure.
"""

from __future__ import annotations

import pytest
from device_policy import REQUIRE_BROWSER_ENV, unavailable

pytestmark = [pytest.mark.integration, pytest.mark.enable_socket]


@pytest.fixture
def clean_sessions():
    from services.browser import session as browser_session

    browser_session.close_all()
    yield
    browser_session.close_all()


def test_the_visitor_builds_a_working_chrome_and_a_real_png(clean_sessions):
    from services.browser import page, shots
    from services.browser import session as browser_session

    allowed, reason = browser_session.available()
    if not allowed:
        unavailable(f'the AI browser is not available here ({reason})', REQUIRE_BROWSER_ENV)
    try:
        session = browser_session.acquire('')
    except Exception as exc:  # the launch names its own missing part in a crawl.* sentence
        unavailable(f'Chrome did not launch: {exc}', REQUIRE_BROWSER_ENV)
        raise
    try:
        assert session.driver.execute_script('return 1 + 1;') == 2
        data, meta = page.screenshot(session)
        assert meta['mode'] == 'viewport'
        assert data.startswith(b'\x89PNG'), 'a screenshot must be a real PNG, not an empty buffer'
        width, height = shots.size_of(data)
        assert width > 0 and height > 0, 'the PNG header must carry the real pixel size'
    finally:
        browser_session.close('')
    assert browser_session.live_count() == 0
