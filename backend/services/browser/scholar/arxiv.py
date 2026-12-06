"""arXiv: preprints as Atom XML, no key.

Documented API (``/api/query``): ``search_query=all:<text>``, ``max_results``, ``sortBy=relevance``.
Each ``<entry>`` carries ``id``, ``title``, ``summary``, ``published``, ``author/name``,
``category``, and optionally ``doi`` / ``journal_ref``. The Atom namespace is the format's own, so the
parser reads by tag rather than by position, and every field degrades to blank when absent.
"""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree

from services.browser import http
from services.browser.scholar.base import ScholarSource, row, year_of
from services.browser.text import plain

ENDPOINT = 'https://export.arxiv.org/api/query'

_NS = {'atom': 'http://www.w3.org/2005/Atom', 'arxiv': 'http://arxiv.org/schemas/atom'}


def fetch(query: str, limit: int, _year_from: int, _deadline: float, _account: str) -> list:
    params = {
        'search_query': f'all:{str(query or "").strip()}',
        'start': 0,
        'max_results': max(1, min(50, int(limit or 10))),
        'sortBy': 'relevance',
    }
    body = http.text_of('arxiv', ENDPOINT, params)
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        from services.browser.errors import BrowserError

        raise BrowserError('ai.browserScholarSource', kind='bad_response', source='arxiv', detail='not Atom') from exc
    rows = []
    for entry in root.findall('atom:entry', _NS):
        rows.append(to_row(entry))
    return rows


def _text(entry, path: str) -> str:
    found = entry.find(path, _NS)
    return plain(found.text, 2000) if found is not None and found.text else ''


def to_row(entry) -> dict:
    identifier = _text(entry, 'atom:id')
    doi = _text(entry, 'arxiv:doi')
    authors = [_text(author, 'atom:name') for author in entry.findall('atom:author', _NS)]
    categories = [str(node.get('term') or '') for node in entry.findall('atom:category', _NS)]
    return row(
        记录ID=identifier.rsplit('/', 1)[-1],
        题名=_text(entry, 'atom:title'),
        作者='; '.join(name for name in authors if name),
        来源期刊=_text(entry, 'arxiv:journal_ref') or 'arXiv',
        年份=year_of(_text(entry, 'atom:published')),
        关键词='; '.join(term for term in categories if term),
        摘要=_text(entry, 'atom:summary'),
        DOI=doi,
        格式='arXiv',
    )


SOURCE = ScholarSource(
    id='arxiv',
    label='arXiv',
    fetch=fetch,
    note='Preprints: peer review is not implied, and many records have no DOI or journal yet.',
)
