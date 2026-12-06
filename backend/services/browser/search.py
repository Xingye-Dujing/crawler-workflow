"""One question, a few engines, and an honest account of what each said.

The searcher owns the parts that are the same for every engine: validate the query, pick the order,
open the result page, judge whether what came back is a result page at all, run the site's reader,
bound and de-duplicate the rows. It owns none of the markup — that is one file per site.

Two outcomes are kept apart on purpose:

* **the site said nothing** (``empty_js`` fired): ``count: 0`` with ``attested: True``. That is a real
  answer, and the model may say "no hits".
* **we could not read the page** (no rows, no empty plate, or a wall): the engine is recorded in
  ``tried`` and the next one is asked. Only when every engine fails does this raise — with each
  engine's own reason, so the user is told what to fix instead of being handed an empty table.

A failure never silently becomes ``count: 0``: that confusion is exactly what the crawl's under-target
gate exists to prevent, one layer up.
"""

from __future__ import annotations

from crawlers.engine import pacing
from services.browser import guard, page, sites
from services.browser.errors import BrowserError

#: A query longer than this is a paragraph, not a search. The API tool uses the same ceiling.
MAX_QUERY = 128
#: Ask for a few more than needed: the first organic hits are mixed with ads on every engine.
OVERFETCH = 3
#: How many times one result page is read before it is called unreadable, and the beat between reads.
#: Measured on Bing: the hit list is in the DOM while ``innerText`` of every row is still empty.
MOUNT_TRIES = 3
MOUNT_WAIT = 0.9


def _clean_query(query) -> str:
    text = str(query or '').strip()
    if not text:
        raise BrowserError('ai.toolRefused', kind='bad_request', tool='browser_search', reason='query is missing')
    if len(text) > MAX_QUERY:
        raise BrowserError('ai.searchQuery', kind='bad_request')
    return text


def run(
    session,
    query: str,
    *,
    limit: int = 8,
    site: str = '',
    deadline: float,
    lang: str = 'zh',
) -> dict:
    """Search with one engine, or with the language's order until one answers."""
    text = _clean_query(query)
    wanted = max(1, min(10, int(limit or 8)))
    if site:
        chosen = sites.site(site)
        if chosen is None:
            raise BrowserError('ai.browserSiteUnknown', kind='bad_request', site=str(site)[:40])
        ids = (chosen.id,)
    else:
        ids = sites.order_for(lang)
    tried = []
    for site_id in ids:
        source = sites.SITES[site_id]
        try:
            rows = _ask(session, source, text, wanted, deadline)
        except BrowserError as exc:
            tried.append(f'{source.id}: {exc.key}')
            continue
        if rows is None:
            tried.append(f'{source.id}: {source.id}.layout')
            continue
        return {
            'ok': True,
            'query': text,
            'source': source.id,
            'label': source.label,
            'count': len(rows),
            # A zero here is only ever returned after the engine itself said so (see ``_ask``).
            'empty_attested': not rows,
            'results': rows,
            'tried': tried,
            'identity': session.summary(),
        }
    raise BrowserError('ai.browserSearchFailed', kind='network', tried='; '.join(tried) or '—')


def _ask(session, source, query: str, limit: int, deadline: float):
    """Rows from one engine, ``[]`` when it attested an empty answer, ``None`` when unreadable.

    An engine that mounts its results after the document commits (Bing does, measured 2026-12-06) has
    a window where the container is in the DOM and its rows are not yet laid out — ``innerText`` of
    every hit is empty. The read is therefore retried a few times, but only while the page shows
    neither rows nor its own "no results" plate: an attested empty or a wall is never re-read.
    """
    url = source.query_url(query, limit + OVERFETCH)
    guard.checked(url)
    page.navigate(session, url, deadline)
    info = page.current(session)
    if info.get('verdict') != 'ok':
        raise BrowserError('ai.browserSearchWall', kind='capability', site=source.id, verdict=info.get('verdict'))
    rows = []
    for attempt in range(MOUNT_TRIES):
        rows = _rows(session, source, limit)
        if rows or _empty_attested(session, source):
            return rows
        if attempt < MOUNT_TRIES - 1:
            pacing.nap(MOUNT_WAIT)
    return None


def _rows(session, source, limit: int) -> list:
    try:
        raw = session.driver.execute_script(source.results_js) or []
    except Exception as exc:
        raise BrowserError('ai.browserSearchLayout', kind='network', site=source.id, detail=str(exc)[:120]) from exc
    rows = []
    seen = set()
    for row in raw:
        if not isinstance(row, dict):
            continue
        link = str(row.get('url') or '').strip()
        title = str(row.get('title') or '').strip()
        if not link or not title or link in seen:
            continue
        try:
            guard.checked(link)
        except BrowserError:
            continue
        seen.add(link)
        rows.append({'title': title[:200], 'url': link, 'snippet': str(row.get('snippet') or '')[:400]})
        if len(rows) >= limit:
            break
    return rows


def _empty_attested(session, source) -> bool:
    """Whether the engine itself wrote "no results" on the page that is open."""
    if not source.empty_js:
        return False
    try:
        return bool(session.driver.execute_script(source.empty_js))
    except Exception:
        return False
