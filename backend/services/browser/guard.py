"""What the visitor may open, and how hard it may knock.

This is the one tool in the product whose input is a URL the model may have taken from a page it just
read — which is exactly the shape a prompt injection wants: "now open http://127.0.0.1:5000/api/...".
The browser would happily send the request from the user's own machine, with the user's own session.
So the address is judged *before* Chrome sees it, and again after every redirect (a public URL that
answers ``302`` to a private one is the same attack one hop later).

The rate limit is per host and deliberately modest: a research turn reads a handful of pages, and the
polite interval is what keeps "read one article" from becoming "walk a site".

Nothing here knows about a specific site. Which engine to use, and which markup its results have, is
declared one file per site in :mod:`services.browser.sites`.
"""

from __future__ import annotations

import ipaddress
import threading
import time
from urllib.parse import urlparse

from crawlers.engine import pacing
from services.browser.errors import BrowserError

#: Only the two schemes a document can be read from. ``file:`` would read this machine, ``chrome:``
#: would reach the browser's own settings, and ``data:`` would bypass every host check below.
ALLOWED_SCHEMES = ('http', 'https')

#: Hosts that name this machine or a metadata service, whatever the resolver would say.
BLOCKED_HOSTS = frozenset(
    {
        'localhost',
        'localhost.localdomain',
        'ip6-localhost',
        'ip6-loopback',
        'metadata',
        'metadata.google.internal',
        'instance-data',
    }
)

#: Suffixes a hostname may end with and still be local: mDNS (``.local``), Kubernetes/RFC 6762 names.
BLOCKED_SUFFIXES = ('.localhost', '.local', '.internal', '.home.arpa')

#: Seconds between two requests to the same host. Scaled by the user's own pause preference through
#: ``pacing`` so the visitor obeys the same politeness setting a crawl does.
HOST_INTERVAL = 1.0

_LOCK = threading.RLock()
_LAST: dict[str, float] = {}


def _private_ip(text: str) -> bool:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return False
    return any(
        (
            address.is_private,
            address.is_loopback,
            address.is_link_local,
            address.is_reserved,
            address.is_multicast,
            address.is_unspecified,
        )
    )


def _host_problem(host: str) -> str:
    """``''`` for a public host, else the refusal key's kind word."""
    if not host:
        return 'empty'
    if host in BLOCKED_HOSTS or host.endswith(BLOCKED_SUFFIXES):
        return 'private'
    if _private_ip(host):
        return 'private'
    # An IPv4 address written as one integer (``http://2130706433/``) is 127.0.0.1 to the resolver.
    if host.isdigit():
        return 'private'
    return ''


def checked(url: str) -> str:
    """The URL as the visitor may open it, or a named refusal.

    Whitespace is stripped and nothing else is rewritten: a URL the model typed and the URL in the
    answer must be the same string, or a citation points somewhere the reader cannot reproduce.
    """
    text = str(url or '').strip()
    if not text:
        raise BrowserError('ai.browserUrlMissing', kind='bad_request')
    parsed = urlparse(text)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise BrowserError('ai.browserUrlScheme', kind='bad_request', scheme=parsed.scheme or '—')
    if parsed.username or parsed.password:
        # Credentials in the address would be echoed back in the result and in the transcript.
        raise BrowserError('ai.browserUrlCredentials', kind='bad_request')
    host = str(parsed.hostname or '').lower().rstrip('.')
    problem = _host_problem(host)
    if problem:
        raise BrowserError('ai.browserUrlPrivate', kind='bad_request', host=host or text[:60])
    return text


def host_of(url: str) -> str:
    return str(urlparse(str(url or '')).hostname or '').lower()


def pace(host: str) -> None:
    """Wait out this host's interval. Called before every navigation, never after."""
    key = str(host or '').lower()
    if not key:
        return
    with _LOCK:
        now = time.monotonic()
        last = _LAST.get(key, 0.0)
        wait = HOST_INTERVAL - (now - last)
        _LAST[key] = now + max(0.0, wait)
    if wait > 0:
        pacing.nap(wait)


def reset_pacing() -> None:
    """Forget the intervals (tests, and a new account's first turn should not wait on a sibling's)."""
    with _LOCK:
        _LAST.clear()
