"""Crossref: DOI-centred metadata, the registration agency's own record.

Documented API (``/works``): ``query.bibliographic`` matches a citation-like string, ``rows`` bounds
the page, ``filter=from-pub-date:YYYY-01-01`` floors the year, and each item carries ``DOI``,
``title``, ``author`` (family/given), ``container-title``, ``issued.date-parts``, ``volume``,
``issue``, ``page``, ``subject`` and — for publishers that deposit it — ``abstract`` (JATS XML, so the
tags are stripped) and ``reference``.
"""

from services.browser import http
from services.browser.scholar.base import ScholarSource, authors, row, year_of
from services.browser.text import plain

ENDPOINT = 'https://api.crossref.org/works'


def _first(value, limit: int = 300) -> str:
    if isinstance(value, (list, tuple)):
        value = value[0] if value else ''
    return plain(value, limit)


def fetch(query: str, limit: int, year_from: int, _deadline: float, _account: str) -> list:
    params = {
        'query.bibliographic': str(query or '').strip(),
        'rows': max(1, min(50, int(limit or 10))),
    }
    if int(year_from or 0) > 0:
        params['filter'] = f'from-pub-date:{int(year_from)}-01-01'
    payload = http.json_of('crossref', ENDPOINT, params)
    items = ((payload.get('message') or {}).get('items')) or []
    return [to_row(item) for item in items if isinstance(item, dict)]


def _references(item: dict) -> str:
    lines = []
    for entry in item.get('reference') or ():
        if not isinstance(entry, dict):
            continue
        text = str(entry.get('unstructured') or '').strip()
        if not text:
            parts = [
                str(entry.get('author') or ''),
                str(entry.get('article-title') or entry.get('volume-title') or ''),
                str(entry.get('journal-title') or ''),
                str(entry.get('year') or ''),
                str(entry.get('DOI') or ''),
            ]
            text = '. '.join(part for part in parts if part)
        if text:
            lines.append(text)
    return '\n'.join(lines)[:4000]


def to_row(item: dict) -> dict:
    issued = (item.get('issued') or {}).get('date-parts') or []
    return row(
        记录ID=str(item.get('DOI') or ''),
        题名=_first(item.get('title')),
        作者=authors(item.get('author')),
        作者单位='; '.join(
            str(entry.get('name') or '') for entry in item.get('author') or () if isinstance(entry, dict)
        ),
        来源期刊=_first(item.get('container-title'), 200),
        年份=year_of(issued),
        卷=str(item.get('volume') or ''),
        期=str(item.get('issue') or ''),
        页码=str(item.get('page') or ''),
        关键词='; '.join(plain(value, 60) for value in item.get('subject') or ()),
        摘要=plain(item.get('abstract'), 2000),
        参考文献=_references(item),
        DOI=str(item.get('DOI') or ''),
        格式='Crossref',
        引用次数=item.get('is-referenced-by-count'),
    )


SOURCE = ScholarSource(
    id='crossref',
    label='Crossref',
    fetch=fetch,
    note='DOI authority; abstracts appear only when the publisher deposited one.',
)
