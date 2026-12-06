"""Offering a saved cookie jar to whatever document is open.

Two steps, and nothing else: a stored cookie reduced to the saveable subset ``add_cookie`` accepts,
and that subset offered to the page. Both were written inside :class:`~crawlers.core.crawler.Crawler`
for the crawl path, and the AI workspace's real browser needs the same two steps without being a
crawl. Keeping them here means a cookie planted by a crawl and one planted by the visitor cannot be
normalized differently — the interesting failures (a float ``expiry``, an unparsable ``sameSite``,
a host-only cookie the current document refuses) were measured once and must stay measured once.

What is deliberately NOT here: which hosts a jar must be offered to, and how a navigation that never
committed is re-driven. Those are the crawler's own answers (its class attributes and ``NAV_RETRY``
story), and the visitor has its own; a shared helper that guessed either would be a second opinion.
"""

#: The cookie fields a browser will accept back. ``save_cookies`` writes whatever the driver
#: reported, including fields ``add_cookie`` refuses, which used to make a reload silently no-op.
_SAVEABLE = ('domain', 'path', 'secure', 'httpOnly')
_SAME_SITE = ('Strict', 'Lax', 'None')


def payload(raw) -> dict | None:
    """The saveable subset of one stored cookie, or ``None`` when it cannot be planted at all."""
    if not isinstance(raw, dict):
        return None
    name = str(raw.get('name') or '')
    if not name:
        return None
    cookie = {'name': name, 'value': str(raw.get('value', ''))}
    for key in _SAVEABLE:
        if raw.get(key) is not None:
            cookie[key] = raw[key]
    if raw.get('sameSite') in _SAME_SITE:
        cookie['sameSite'] = raw['sameSite']
    try:
        if raw.get('expiry') is not None:
            cookie['expiry'] = int(float(raw['expiry']))
    except (TypeError, ValueError):
        pass
    return cookie


def plant(driver, cookies: list) -> tuple[int, list]:
    """Offer *cookies* to the page that is open; return ``(accepted, refused)``.

    A cookie whose domain does not match the current document raises, and an expired one raises
    too; both are kept for the next host rather than dropped, and neither aborts the rest of the
    list. The caller decides what "next host" means.
    """
    accepted = 0
    refused = []
    for raw in cookies or ():
        cookie = payload(raw)
        if not cookie:
            continue
        try:
            driver.add_cookie(cookie)
        except Exception:
            refused.append(raw)
            continue
        accepted += 1
    return accepted, refused
