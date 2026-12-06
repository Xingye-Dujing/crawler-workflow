"""Reaching a platform's saved login from a browser that owns no profile.

The visitor launches on a throwaway profile, so it has no session of its own. What it may borrow is
the *saved snapshot* the user already took for a platform — the same file a fresh crawl would plant
— and only on a host that platform really serves. Three rules make that safe:

* **Host-scoped.** The platform is found from the address through ``crawlers.cookie_hosts``, which is
  read off the crawler class itself. A jar is never offered to a host its platform does not own, so a
  zhihu cookie can never reach an engine or another site.
* **Default login only.** A named account is a different person on that site; picking one would be a
  guess, and this product refuses to guess a login. No default jar means anonymous, and the result
  says so rather than pretending.
* **Never written back.** A site that rotates its session (weibo's ``SUB``/``SUBP``) must keep the
  rotated value in the profile that owns it. The visitor reads a snapshot and throws the browser away.

The plant is attempted once per platform per browser, and a failure is recorded as "anonymous"
instead of being retried on every page: the first attempt is a fact about the jar, not about the page.
"""

from __future__ import annotations

import json
import os

from runtime import paths
from sessions.cookies import CookieManager

from crawlers import CRAWLERS, cookie_hosts, crawler_class
from crawlers.core import session_cookies
from services.browser import guard, page
from services.browser.errors import BrowserError


def platform_for_host(host: str) -> str:
    """The crawl platform that owns *host*, or ``''``. Suffix-matched on dot boundaries."""
    name = str(host or '').lower().rstrip('.')
    if not name:
        return ''
    best = ''
    best_platform = ''
    for platform in CRAWLERS:
        for domain in cookie_hosts(platform):
            owner = str(domain or '').lower().rstrip('.')
            if not owner:
                continue
            # Prefer the longest match: ``kns.cnki.net`` must not be attributed to a broader host.
            if (name == owner or name.endswith('.' + owner) or owner.endswith('.' + name)) and len(owner) > len(best):
                best, best_platform = owner, platform
    return best_platform if best else ''


def _jar(platform: str, account: str) -> list:
    """The default login's saved cookies for *platform*, or ``[]`` (a platform with no jar)."""
    path = jar_path(platform, account)
    if not path:
        return []
    try:
        with open(path, encoding='utf-8') as handle:
            rows = json.load(handle)
    except (OSError, ValueError):
        return []
    return rows if isinstance(rows, list) else []


def jar_path(platform: str, account: str) -> str:
    """The saved cookie file for *platform*'s default login, or ``''`` when there is none."""
    if not CookieManager.is_supported(platform):
        return ''
    try:
        path = CookieManager(paths.for_account(account).cookie_dir).path_for(platform, '')
    except ValueError:
        return ''
    return path if os.path.isfile(path) else ''


def plant_for(session, url: str, deadline: float) -> dict:
    """Offer the owning platform's saved login to this browser before the page is opened."""
    host = guard.host_of(url)
    platform = platform_for_host(host)
    if not platform or platform in session.planted:
        return session.identity.get(platform or '', {})
    session.planted.add(platform)
    jar = _jar(platform, session.account)
    if not jar:
        session.identity[platform] = {'platform': platform, 'cookies': 0}
        return session.identity[platform]
    crawler = crawler_class(platform)
    login_url = str(getattr(crawler, 'login_url', '') or '')
    if not login_url:
        session.identity[platform] = {'platform': platform, 'cookies': 0}
        return session.identity[platform]
    try:
        page.navigate(session, login_url, deadline)
        applied, _refused = session_cookies.plant(session.driver, jar)
    except BrowserError:
        applied = 0
    session.identity[platform] = {'platform': platform, 'cookies': int(applied)}
    return session.identity[platform]
