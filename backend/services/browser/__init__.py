"""The AI workspace's real browser: one Chrome a research turn may read the web with.

This package is a *visitor*, never a crawler. It holds no platform selectors, no cursor, no sink and
no ledger row; it opens a page, reads it, shows what is interactable, and takes a picture. Site facts
(the search engines' result markup) live one-per-file in :mod:`services.browser.sites`, the same rule
the crawl platforms follow.

Why it exists separately from ``crawlers/``: a crawl is a stream of rows with resume semantics that
must never lose one, while a research read is one page whose answer is "what does this say". Sharing
the Chrome *assembly* (``crawlers.core.browser``) keeps one driver story on every OS; sharing the
crawl *contract* would make a chat turn settle DONE or PARTIAL over a web page.

Local only by construction: a hosted account has no machine with a browser, and
:func:`services.browser.session.available` is the one place that fact is decided.
"""

from services.browser.errors import BrowserError

__all__ = ['BrowserError']
