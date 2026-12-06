"""One Chrome per account, on a throwaway profile, owned by the AI workspace.

The unit of ownership is the **account**, not the conversation: a browser costs a second or two and a
few hundred megabytes, one browser is one device to a site, and two chats by the same person finding
the same open page is a feature (the second question is usually about what the first one found). The
session id the caller passes is only recorded for the source ledger.

Three decisions live here and nowhere else:

* **throwaway profile.** ``profile_dir=None`` makes Selenium use a temporary user-data-dir, so the
  visitor never claims a platform's profile lock (a crawl may hold it) and never inherits the site's
  view of that device. A saved login still reaches it — planted from the account's cookie file, the
  same import-once snapshot a fresh crawl would use — but the visitor never writes the jar back:
  rotation belongs to the crawl profile, and re-planting an older snapshot is how a live weibo
  session gets thrown away.
* **one live browser.** A second concurrent operation waits on the session's own lock instead of
  opening a second window: Selenium's client is not thread-safe, and two threads driving one driver
  interleave their commands.
* **idle retirement.** A chat that asked one question and left must not keep a Chrome process alive.
  The next acquisition retires stale sessions, so no sweeper thread and no clock of its own.

Cloud is BrowserError here, before anything is launched, because that is the server's verdict — the panel
holds no second opinion and the tool layer only repeats this sentence.
"""

from __future__ import annotations

import atexit
import threading
import time

from core.config import Config
from core.refs import as_bool
from runtime import paths, settings

from crawlers.core import browser as chrome
from services.browser.errors import BrowserError

#: A session older than this in *use* terms is retired on the next acquisition.
DEFAULT_IDLE_SECONDS = 180


def _int_setting(key: str, fallback: int) -> int:
    try:
        return int(float(settings.get_setting(key)))
    except (KeyError, TypeError, ValueError):
        return int(fallback)


def _visible() -> bool:
    return as_bool(settings.get_setting('ai_browser_visible'))


def _enabled() -> bool:
    return as_bool(settings.get_setting('ai_allow_browser'))


def _idle_seconds() -> int:
    return max(30, _int_setting('ai_browser_idle_seconds', DEFAULT_IDLE_SECONDS))


def available() -> tuple[bool, str]:
    """``(may this host browse, the refusal key when it may not)`` — the one verdict."""
    if Config.CLOUD_MODE:
        return False, 'ai.browserCloud'
    if not _enabled():
        return False, 'ai.browserDisabled'
    return True, ''


class Session:
    """One live browser plus what it has already done for this account."""

    def __init__(self, account: str, driver, conversation_id: str = ''):
        self.account = str(account or '')
        self.driver = driver
        self.conversation_id = str(conversation_id or '')
        self.created_at = time.monotonic()
        self.last_used = self.created_at
        #: A Selenium client driven by one thread at a time; acquired for the whole operation.
        self.lock = threading.RLock()
        #: Platforms whose saved jar has already been offered to this browser.
        self.planted: set[str] = set()
        #: What the browser turned out to be, per platform: ``{'platform': 'zhihu', 'cookies': 12}``.
        self.identity: dict[str, dict] = {}

    @property
    def idle(self) -> float:
        return time.monotonic() - self.last_used

    def touch(self) -> None:
        self.last_used = time.monotonic()

    def summary(self) -> dict:
        """What an answer may honestly say about who it browsed as."""
        if not self.identity:
            return {'anonymous': True}
        rows = [row for row in self.identity.values() if row.get('cookies')]
        if not rows:
            return {'anonymous': True}
        return {'logins': rows, 'anonymous': False}

    def close(self) -> None:
        driver, self.driver = self.driver, None
        if driver is not None:
            chrome.close_driver(driver)


_LOCK = threading.RLock()
_SESSIONS: dict[str, Session] = {}


def _key(account: str) -> str:
    return str(account or '')


def _retire_idle() -> None:
    """Close sessions nobody touched recently. Caller holds ``_LOCK``.

    A session whose own lock is held is in the middle of a call: closing it there would kill the
    browser under a running tool, so it is skipped and retired on a later acquisition instead.
    """
    limit = _idle_seconds()
    for key, session in list(_SESSIONS.items()):
        if session.idle <= limit:
            continue
        if not session.lock.acquire(blocking=False):
            continue
        try:
            _SESSIONS.pop(key, None)
            session.close()
        finally:
            session.lock.release()


def acquire(account: str, conversation_id: str = '') -> Session:
    """The account's live browser, launched if there is none. Raises ``BrowserError`` by name."""
    allowed, key = available()
    if not allowed:
        raise BrowserError(key)
    with _LOCK:
        _retire_idle()
        session = _SESSIONS.get(_key(account))
        if session is not None and session.driver is not None:
            session.touch()
            if conversation_id:
                session.conversation_id = str(conversation_id)
            return session
        driver = _launch()
        session = Session(account, driver, conversation_id)
        _SESSIONS[_key(account)] = session
        return session


def _launch():
    """Build one Chrome exactly as a crawl would, on a throwaway profile, with images on.

    ``needs_images=True`` is not a preference: the blocker a crawl sets for speed also removes every
    ``<img>``, and a screenshot of an image-less page is a screenshot of the wrong page. The window
    is visible only when the user asked to watch (``ai_browser_visible``), which is also the escape
    hatch for a captcha: the person solves it in the window, the browser keeps going.
    """
    try:
        return chrome.launch(
            headless=not _visible(),
            profile_dir=None,
            needs_images=True,
            domain='ai-browser',
        )
    except ValueError as exc:
        # ``chrome.launch`` already names the missing Chrome/driver in an actionable sentence
        # (installer component vs a 设置 path); repeating it is the point — the reader needs the
        # sentence, not our key.
        raise BrowserError('ai.browserUnavailable', detail=str(exc)) from exc


def close(account: str) -> None:
    with _LOCK:
        session = _SESSIONS.pop(_key(account), None)
    if session is not None:
        session.close()


def close_all() -> None:
    with _LOCK:
        rows = list(_SESSIONS.values())
        _SESSIONS.clear()
    for session in rows:
        session.close()


def live_count() -> int:
    with _LOCK:
        return len(_SESSIONS)


def shot_dir(account: str) -> str:
    """Where this account's screenshots live, resolved at call time (never a module constant)."""
    return str(paths.for_account(account).ai_browser_dir)


atexit.register(close_all)
