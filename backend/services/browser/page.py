"""Reading one page: navigate, say what is there, show what is clickable, take a picture.

Every function takes a live :class:`~services.browser.session.Session` and a ``deadline`` on the
monotonic clock — one tool call is one bounded piece of work, and the bound is read once at the top
rather than a timeout per Selenium command. A page that will not arrive is a named refusal, not an
empty reading: "I could not read it" and "it says nothing" are different answers and this product
has already paid for confusing them (the crawl's under-target gate).

The verdict comes from :mod:`crawlers.engine.wall`, the same table a crawl uses, so a login wall the
crawler names cannot be described by the assistant as "no results". The verdict is returned, not
raised: a login page is a real page, and telling the user "this is behind a login" is the useful
answer. Only an unreachable document raises.

Element indices (``data-cixi-i``) are assigned per snapshot: ``open`` returns them, ``act`` uses them,
and a second snapshot renumbers. That is deliberate — a stale index must not silently click whatever
now sits in that position, so an index that no longer exists is a named refusal.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import time
from urllib.parse import urlparse

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

from crawlers.core import browser as chrome
from crawlers.engine import pacing, wall
from services.browser import guard
from services.browser.errors import BrowserError

#: How much page text one read may hand the model. An article's argument lives well inside this; a
#: whole page rarely does, and the cut is reported so the model knows it read the beginning.
TEXT_CHARS = 20000
#: Interactive elements listed in one snapshot. A page with more is a page a click will not navigate.
MAX_ELEMENTS = 80
#: The largest full-page screenshot Chrome will happily encode (a longer clip is BrowserError by the
#: browser and by the PNG reader downstream anyway).
MAX_SHOT_PX = 8000

_READ_JS = r"""
return (function () {
    var picks = document.querySelectorAll(
        'article, main, [role=main], #content, .article, .markdown-body, .post, .entry-content'
    );
    var best = null, bestLen = 0;
    for (var i = 0; i < picks.length; i++) {
        var value = picks[i].innerText || '';
        if (value.length > bestLen) { bestLen = value.length; best = picks[i]; }
    }
    var text = (bestLen >= 400) ? (best.innerText || '') : (document.body ? document.body.innerText || '' : '');
    return {
        title: document.title || '',
        url: location.href,
        uri: document.documentURI || '',
        text: text
    };
})();
"""

_ELEMENTS_JS = r"""
return (function () {
    var nodes = document.querySelectorAll(
        'a[href], button, input, textarea, select, [role=button], [onclick], [contenteditable=true]'
    );
    var out = [], n = 0;
    for (var i = 0; i < nodes.length; i++) {
        var el = nodes[i];
        var rect = el.getBoundingClientRect();
        if (rect.width <= 1 || rect.height <= 1) { continue; }
        if (out.length >= 80) { break; }
        el.setAttribute('data-cixi-i', String(n));
        var label = (el.innerText || el.value || el.getAttribute('aria-label') || el.placeholder || '');
        out.push({
            i: n,
            tag: el.tagName.toLowerCase(),
            text: String(label).replace(/\s+/g, ' ').trim().slice(0, 60),
            href: el.getAttribute('href') || '',
            type: el.getAttribute('type') || ''
        });
        n++;
    }
    return out;
})();
"""

_TYPE_JS = r"""
return (function () {
    var el = document.querySelector('[data-cixi-i="' + arguments[0] + '"]');
    if (!el) { return false; }
    el.focus();
    var proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
    var setter = Object.getOwnPropertyDescriptor(proto, 'value');
    if (setter && setter.set) { setter.set.call(el, arguments[1]); } else { el.value = arguments[1]; }
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
    return true;
})();
"""

_CLICK_JS = r"""
return (function () {
    var el = document.querySelector('[data-cixi-i="' + arguments[0] + '"]');
    if (!el) { return false; }
    el.scrollIntoView({block: 'center'});
    el.click();
    return true;
})();
"""


def _remaining(deadline: float) -> float:
    return max(0.5, float(deadline) - time.monotonic())


#: Schemes the browser itself owns. A document here is not the page that was asked for.
_INTERNAL_PREFIXES = ('about:', 'chrome:', 'chrome-extension:', 'edge:', 'devtools:', 'data:')


def _document(driver):
    """``[readyState, href, documentURI]`` read in one call, or ``None`` when the renderer is busy."""
    try:
        return driver.execute_script('return [document.readyState, location.href, document.documentURI];')
    except WebDriverException:
        return None


def _settle(driver, deadline: float, requested: str = '') -> None:
    """Wait for the document that was ASKED FOR to commit and finish, then one beat.

    ``page_load_strategy='eager'`` (the crawl's own setting) lets ``driver.get`` return while the
    previous document is still the one a script reads — measured 2026-12-06 on a live read: the
    ``about:blank`` startup page answered ``readyState=complete`` and ``innerText=''``, so the page was
    read as empty and its screenshot (taken a moment later) showed content. Waiting only for
    ``readyState`` therefore waits for the wrong document; a real navigation is recognised by the
    address leaving the browser's own schemes.
    """
    limit = min(_remaining(deadline), 20.0)
    stop = time.monotonic() + limit
    expect_document = bool(requested) and not str(requested).startswith(_INTERNAL_PREFIXES)
    while time.monotonic() < stop:
        info = _document(driver)
        if isinstance(info, list) and len(info) >= 2:
            state = str(info[0] or '')
            href = str(info[1] or '')
            parked = href.startswith(_INTERNAL_PREFIXES)
            if state == 'complete' and (not parked or not expect_document):
                break
        pacing.nap(0.4)
    pacing.nap(0.4)


def navigate(session, url: str, deadline: float) -> None:
    """Go to one address under the visitor's rules: judged, paced, bounded, then settled."""
    guard.checked(url)
    guard.pace(guard.host_of(url))
    try:
        chrome.bounded_get(session.driver, url, min(_remaining(deadline), 45.0), 'browser navigation')
    except TimeoutError as exc:
        raise BrowserError('ai.browserTimeout', kind='network', url=_short(url)) from exc
    except WebDriverException as exc:
        raise BrowserError('ai.browserUnreachable', kind='network', url=_short(url), detail=_first_line(exc)) from exc
    _settle(session.driver, deadline, url)


def _short(value: str, limit: int = 120) -> str:
    text = str(value or '')
    return text if len(text) <= limit else text[:limit] + '…'


def _first_line(exc) -> str:
    text = str(exc or '').strip()
    return text.splitlines()[0][:200] if text else ''


def visit(session, url: str, deadline: float, *, max_chars: int = TEXT_CHARS) -> dict:
    """Open *url* (planting a saved login first when the host is a known platform) and read it."""
    from services.browser import cookies

    cookies.plant_for(session, url, deadline)
    navigate(session, url, deadline)
    reading = summarize(session, url, max_chars=max_chars)
    _remember(session, reading)
    return reading


def _remember(session, reading: dict) -> None:
    """One ledger line per page read on the user's behalf; a ledger write never fails the read."""
    from services.browser import ledger

    with contextlib.suppress(Exception):  # an unreadable tree is a ledger problem, not a page problem
        ledger.record(
            session.account,
            url=str(reading.get('url') or reading.get('requested') or ''),
            title=str(reading.get('title') or ''),
            verdict=str(reading.get('verdict') or ''),
            chars=int(reading.get('chars') or 0),
            sha256=str(reading.get('sha256') or ''),
        )


def summarize(session, requested: str, *, max_chars: int = TEXT_CHARS) -> dict:
    """The page as the model reads it: title, final address, verdict, text, clickable elements."""
    driver = session.driver
    try:
        page = driver.execute_script(_READ_JS) or {}
    except WebDriverException as exc:
        raise BrowserError(
            'ai.browserUnreadable', kind='network', url=_short(requested), detail=_first_line(exc)
        ) from exc
    if not isinstance(page, dict):
        page = {}
    text = str(page.get('text') or '')
    title = str(page.get('title') or '')
    address = str(page.get('url') or getattr(driver, 'current_url', '') or '')
    uri = str(page.get('uri') or '')
    verdict = wall.classify(address, text[:2000], title, uri)
    if verdict == 'unreachable':
        raise BrowserError('ai.browserUnreachable', kind='network', url=_short(address or requested))
    elements = []
    if verdict == 'ok':
        # A wall's form is deliberately NOT listed: the assistant may report "this is behind a
        # login", never type into it. Credentials are the person's, in the visible window.
        try:
            elements = driver.execute_script(_ELEMENTS_JS) or []
        except WebDriverException:
            elements = []
    cut = text[: max(200, int(max_chars))]
    return {
        'ok': True,
        'requested': requested,
        'url': address,
        'title': title,
        'verdict': verdict,
        'chars': len(text),
        'truncated': len(text) > len(cut),
        'text': cut,
        'elements': [row for row in elements if isinstance(row, dict)][:MAX_ELEMENTS],
        'identity': session.summary(),
        # The ledger keeps this so a table row can prove the text it stored is the text that was read.
        'sha256': hashlib.sha256(text.encode('utf-8', 'replace')).hexdigest(),
    }


def current(session) -> dict:
    """The page that is already open — no navigation, no pacing."""
    return summarize(session, str(getattr(session.driver, 'current_url', '') or ''))


def screenshot(session, *, full: bool = False, element: int | None = None) -> tuple[bytes, dict]:
    """A PNG of the page (or one element), with what the reader may need to judge it."""
    driver = session.driver
    if element is not None:
        try:
            node = driver.find_element(By.CSS_SELECTOR, f'[data-cixi-i="{int(element)}"]')
            driver.execute_script('arguments[0].scrollIntoView({block: "center"});', node)
            return node.screenshot_as_png, {'mode': 'element', 'element': int(element)}
        except (WebDriverException, ValueError) as exc:
            raise BrowserError('ai.browserTarget', kind='bad_request', index=element) from exc
    if full:
        try:
            metrics = driver.execute_cdp_cmd('Page.getLayoutMetrics', {})
            size = metrics.get('cssContentSize') or metrics.get('contentSize') or {}
            width = int(float(size.get('width') or 0))
            height = int(float(size.get('height') or 0))
            if width <= 0 or height <= 0:
                raise ValueError('empty layout metrics')
            clipped = height > MAX_SHOT_PX
            height = min(height, MAX_SHOT_PX)
            raw = driver.execute_cdp_cmd(
                'Page.captureScreenshot',
                {
                    'format': 'png',
                    'captureBeyondViewport': True,
                    'clip': {'x': 0, 'y': 0, 'width': width, 'height': height, 'scale': 1},
                },
            )
            data = base64.b64decode(str(raw.get('data') or ''))
            if not data:
                raise ValueError('empty screenshot')
            return data, {'mode': 'full', 'clipped': clipped, 'width': width, 'height': height}
        except Exception:
            # An old driver (or a session mid-teardown) cannot capture beyond the viewport. A viewport
            # shot is a real screenshot; saying which one it is keeps the claim true.
            pass
    return driver.get_screenshot_as_png(), {'mode': 'viewport'}


#: What one action may be. A closed list: an "execute this script" action would make the visitor an
#: execution surface, which is the Python extension's job and stays behind its own switch.
ACTIONS = ('click', 'type', 'press', 'scroll', 'back', 'wait')


def act(session, action: str, *, target: str = '', value: str = '', deadline: float) -> dict:
    """One bounded interaction, then a fresh reading of wherever the page ended up."""
    name = str(action or '').strip().lower()
    if name not in ACTIONS:
        raise BrowserError('ai.browserAction', kind='bad_request', action=name or '—')
    driver = session.driver
    index = _index(target)
    if name in ('click', 'type', 'press') and index is None:
        raise BrowserError('ai.browserTarget', kind='bad_request', index=target or '—')
    try:
        if name == 'click':
            if not driver.execute_script(_CLICK_JS, index):
                raise BrowserError('ai.browserTargetGone', kind='bad_request', index=index)
        elif name == 'type':
            if not driver.execute_script(_TYPE_JS, index, str(value or '')):
                raise BrowserError('ai.browserTargetGone', kind='bad_request', index=index)
        elif name == 'press':
            node = driver.find_element(By.CSS_SELECTOR, f'[data-cixi-i="{index}"]')
            key = {'enter': Keys.ENTER, 'escape': Keys.ESCAPE, 'tab': Keys.TAB}.get(
                str(value or 'enter').strip().lower(), Keys.ENTER
            )
            node.send_keys(key)
        elif name == 'scroll':
            driver.execute_script('window.scrollBy(0, window.innerHeight * arguments[0]);', _scroll_steps(value))
        elif name == 'back':
            driver.execute_script('history.back();')
        elif name == 'wait':
            pacing.nap(min(_seconds(value), _remaining(deadline)))
    except WebDriverException as exc:
        raise BrowserError('ai.browserActionFailed', kind='network', action=name, detail=_first_line(exc)) from exc
    if name != 'wait':
        _settle(driver, deadline)
    return current(session)


def _index(target):
    try:
        number = int(str(target or '').strip())
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _scroll_steps(value) -> int:
    try:
        number = int(float(str(value or '1')))
    except (TypeError, ValueError):
        number = 1
    return max(-5, min(5, number))


def _seconds(value) -> float:
    try:
        return max(0.5, min(10.0, float(str(value or '1'))))
    except (TypeError, ValueError):
        return 1.0


def host_label(url: str) -> str:
    """The registrable-looking host for a message, never a full path (a result can be long)."""
    return str(urlparse(str(url or '')).hostname or '')
