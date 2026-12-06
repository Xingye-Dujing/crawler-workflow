"""A bounded corpus: a query's top hits (or the URLs the user named), read one page at a time.

This is the bridge from "read a page for me" to "these articles are now a table the canvas can analyse".
It is deliberately small: at most :data:`MAX_PAGES` pages per call, one page's text capped at
:data:`PAGE_CHARS`, and every page either becomes a row or a named failure. A wall, an empty document
or a timeout is never stored as a row with no text — that is how an empty corpus would look complete.

The clock is the caller's ``deadline``: the walk shares one budget rather than buying eight fresh
timeouts, so a slow site ends the call short (with the undelivered targets in ``failed``) instead of
keeping the turn waiting.
"""

from __future__ import annotations

from datetime import UTC, datetime

from i18n import t
from services.browser import guard, page, search
from services.browser.errors import BrowserError

#: One call reads at most this many pages. A corpus that wants more is a crawl, and the canvas owns that.
MAX_PAGES = 8
#: Per-page text kept in the table, the same ceiling ``browser_open`` gives the model.
PAGE_CHARS = 20000

#: The columns of a collected table, in reading order.
COLUMNS = ('标题', '链接', '摘要', '正文', '来源', '抓取时间', '正文哈希', '字数')


def _now() -> str:
    return datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')


def _targets(session, query: str, urls, limit: int, site: str, deadline: float, lang: str) -> list:
    if query:
        found = search.run(
            session, query, limit=max(1, min(MAX_PAGES, int(limit or 5))), site=site, deadline=deadline, lang=lang
        )
        return [(hit.get('title') or '', hit.get('url') or '', hit.get('snippet') or '') for hit in found['results']]
    rows = []
    for value in urls or ():
        text = str(value or '').strip()
        if text:
            rows.append(('', text, ''))
    return rows


def run(
    session,
    *,
    query: str = '',
    urls=None,
    limit: int = 5,
    site: str = '',
    deadline: float,
    lang: str = 'zh',
) -> dict:
    """Read the targets and answer rows plus the named failures; raises when there is nothing to read."""
    targets = _targets(session, str(query or '').strip(), urls, limit, site, deadline, lang)
    if not targets:
        raise BrowserError('ai.browserCollectNoTargets', kind='bad_request')
    rows = []
    failed = []
    for title, url, snippet in targets[:MAX_PAGES]:
        try:
            reading = page.visit(session, url, deadline)
        except BrowserError as exc:
            failed.append({'url': url, 'reason': t(exc.key, **exc.params)})
            continue
        verdict = str(reading.get('verdict') or '')
        if verdict != 'ok':
            failed.append({'url': url, 'reason': t('ai.browserWallPage', url=url[:120], verdict=verdict)})
            continue
        text = str(reading.get('text') or '').strip()
        if not text:
            failed.append({'url': url, 'reason': t('ai.browserEmptyPage', url=url[:120])})
            continue
        rows.append(
            {
                '标题': title or str(reading.get('title') or ''),
                '链接': str(reading.get('url') or url),
                '摘要': str(snippet or '')[:400],
                '正文': text[:PAGE_CHARS],
                '来源': guard.host_of(url),
                '抓取时间': _now(),
                '正文哈希': str(reading.get('sha256') or ''),
                '字数': len(text),
            }
        )
    return {
        'ok': True,
        'query': str(query or '').strip(),
        'asked': len(targets[:MAX_PAGES]),
        'count': len(rows),
        'columns': list(COLUMNS),
        'rows': rows,
        'failed': failed,
    }
