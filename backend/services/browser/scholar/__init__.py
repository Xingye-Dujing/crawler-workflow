"""Scholarly search across the sources this build has evidence for, normalized to one table.

Default order is the keyless open indices (OpenAlex, Crossref, arXiv, PubMed). 知网 is opt-in because
it needs a saved login and a real browser; naming it is the user's choice, not a guess this module
makes. The two Chinese-facing cases that matter — a topic and a 知网 export — both end up in the same
canonical columns, so a searched table can go straight into the bibliometric node.

Rules the runner owns, so no source repeats them:

* **the year floor is one filter** applied to every source's rows (a known earlier year is dropped; an
  unknown year is kept and stays unknown, because a blank does not prove the row is outside the range);
* **duplicates are one rule**: a DOI first, a folded title second;
* **a failing source is recorded, not fatal** — only when every named source failed does this raise,
  and the sentence carries each one's own reason.
"""

from __future__ import annotations

from services.browser.errors import BrowserError
from services.browser.scholar import arxiv, cnki, crossref, openalex, pubmed
from services.browser.scholar.base import CANONICAL, OPTIONAL, key_of

MODULES = (openalex, crossref, arxiv, pubmed, cnki)

SOURCES = {module.SOURCE.id: module.SOURCE for module in MODULES}

#: What ``sources`` means when the caller names none: keyless, fast, no login.
DEFAULT = ('openalex', 'crossref', 'arxiv', 'pubmed')

MAX_QUERY = 200


def _query(value) -> str:
    text = str(value or '').strip()
    if not text:
        raise BrowserError('ai.toolRefused', kind='bad_request', tool='scholar_search', reason='query is missing')
    if len(text) > MAX_QUERY:
        raise BrowserError('ai.browserScholarQuery', kind='bad_request', limit=MAX_QUERY)
    return text


def _ids(sources) -> tuple:
    if isinstance(sources, str):
        sources = [sources]
    wanted = tuple(str(item or '').strip().lower() for item in (sources or ()) if str(item or '').strip())
    if not wanted:
        return DEFAULT
    unknown = [item for item in wanted if item not in SOURCES]
    if unknown:
        raise BrowserError('ai.browserScholarUnknown', kind='bad_request', source=', '.join(unknown[:4]))
    return wanted


def run(
    query: str,
    *,
    sources=(),
    limit: int = 10,
    year_from: int = 0,
    deadline: float,
    account: str = '',
) -> dict:
    """Ask each named source in order until the ceiling is reached; return canonical rows."""
    text = _query(query)
    ids = _ids(sources)
    wanted = max(1, min(50, int(limit or 10)))
    floor = max(0, min(2100, int(year_from or 0)))
    rows: list[dict] = []
    tried: list[str] = []
    seen: set[str] = set()
    for source_id in ids:
        source = SOURCES[source_id]
        try:
            found = source.fetch(text, wanted, floor, deadline, account) or []
        except BrowserError as exc:
            tried.append(f'{source_id}: {exc.key}')
            continue
        for item in found:
            if not isinstance(item, dict):
                continue
            record = {name: str(item.get(name) or '') for name in CANONICAL}
            for name in OPTIONAL:
                if item.get(name) not in (None, ''):
                    record[name] = str(item.get(name))
            year = record.get('年份') or ''
            if floor and year.isdigit() and int(year) < floor:
                continue
            key = key_of(record)
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            rows.append(record)
            if len(rows) >= wanted:
                break
        if len(rows) >= wanted:
            break
    if not rows and len(tried) >= len(ids):
        raise BrowserError('ai.browserScholarFailed', kind='network', tried='; '.join(tried) or '—')
    return {
        'ok': True,
        'query': text,
        'count': len(rows),
        'results': rows,
        'columns': frame_columns(rows),
        'asked': list(ids),
        'tried': tried,
    }


def frame_columns(rows: list) -> list:
    """The columns a dataset built from *rows* carries: canonical plus any optional one present."""
    extra = [name for name in OPTIONAL if any(name in record for record in rows)]
    return list(CANONICAL) + extra
