"""The one HTTP door for the research sources.

Every open metadata API used here is a plain GET with a JSON (or Atom/XML) body and no key. What this
module adds is the three things a shared caller needs and a source must not re-invent: one
User-Agent, one timeout, and a refusal that names the source and the status instead of letting a
``requests`` exception escape as a tool crash.

A 429 is called out because it is the one answer that tells the user to slow down rather than that the
source is broken.
"""

from __future__ import annotations

import requests

from services.browser.errors import BrowserError

#: A real browser string: some APIs (PubMed in particular) refuse a bare library client.
USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/124.0 Safari/537.36 cai-xihui-research/1.0'
)

TIMEOUT = 25


def _get(source: str, url: str, params: dict | None = None, timeout: int = TIMEOUT):
    try:
        response = requests.get(
            url,
            params=params or {},
            timeout=timeout,
            headers={'User-Agent': USER_AGENT, 'Accept': '*/*'},
        )
    except requests.RequestException as exc:
        raise BrowserError('ai.browserScholarSource', kind='network', source=source, detail=str(exc)[:160]) from exc
    if response.status_code == 429:
        raise BrowserError('ai.browserScholarBusy', kind='network', source=source)
    if response.status_code >= 400:
        raise BrowserError(
            'ai.browserScholarSource', kind='network', source=source, detail=f'HTTP {response.status_code}'
        )
    return response


def json_of(source: str, url: str, params: dict | None = None) -> dict:
    response = _get(source, url, params)
    try:
        payload = response.json()
    except ValueError as exc:
        raise BrowserError(
            'ai.browserScholarSource', kind='bad_response', source=source, detail='the answer was not JSON'
        ) from exc
    return payload if isinstance(payload, dict) else {}


def text_of(source: str, url: str, params: dict | None = None) -> str:
    response = _get(source, url, params)
    # XML declares its own charset; ``response.text`` would trust a header the API sometimes omits.
    try:
        return response.content.decode('utf-8', errors='replace')
    except Exception:  # a body that is not bytes at all (a test double) degrades to the text form
        return str(response.text or '')
