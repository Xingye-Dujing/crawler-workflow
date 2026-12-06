"""OpenAlex: the widest open metadata index, no key, citations included.

Documented API (``/works``): ``search`` is a full-text match, ``filter`` takes
``from_publication_date:YYYY-01-01``, and a work carries ``doi``, ``title``, ``authorships`` (with
institutions), ``primary_location.source``, ``biblio``, ``keywords`` and an ``abstract_inverted_index``
— word to positions, which is why :func:`_abstract` rebuilds the sentence instead of returning the map.
"""

from services.browser import http
from services.browser.scholar.base import ScholarSource, authors, row, year_of
from services.browser.text import plain

ENDPOINT = 'https://api.openalex.org/works'


def fetch(query: str, limit: int, year_from: int, _deadline: float, _account: str) -> list:
    params = {'search': str(query or '').strip(), 'per-page': max(1, min(50, int(limit or 10)))}
    if int(year_from or 0) > 0:
        params['filter'] = f'from_publication_date:{int(year_from)}-01-01'
    payload = http.json_of('openalex', ENDPOINT, params)
    return [to_row(item) for item in payload.get('results') or [] if isinstance(item, dict)]


def _abstract(index) -> str:
    """Rebuild the abstract from OpenAlex's inverted index (``{word: [positions]}``)."""
    if not isinstance(index, dict):
        return ''
    slots: dict[int, str] = {}
    for word, places in index.items():
        for place in places or ():
            try:
                slots[int(place)] = str(word)
            except (TypeError, ValueError):
                continue
    if not slots:
        return ''
    return plain(' '.join(slots[position] for position in sorted(slots)), 2000)


def _institutions(authorships) -> str:
    names = []
    for entry in authorships or ():
        if not isinstance(entry, dict):
            continue
        for place in entry.get('institutions') or ():
            name = str((place or {}).get('display_name') or '').strip()
            if name and name not in names:
                names.append(name)
    return '; '.join(names[:10])


def _keywords(item: dict) -> str:
    names = []
    for entry in item.get('keywords') or ():
        name = str((entry or {}).get('display_name') or '').strip()
        if name:
            names.append(name)
    if not names:
        for entry in item.get('concepts') or ():
            name = str((entry or {}).get('display_name') or '').strip()
            if name:
                names.append(name)
    return '; '.join(names[:12])


def to_row(item: dict) -> dict:
    location = item.get('primary_location') or {}
    source = location.get('source') or {}
    biblio = item.get('biblio') or {}
    first = str(biblio.get('first_page') or '').strip()
    last = str(biblio.get('last_page') or '').strip()
    pages = f'{first}-{last}' if first and last and first != last else first or last
    doi = str(item.get('doi') or '').replace('https://doi.org/', '').strip()
    return row(
        记录ID=str(item.get('id') or doi or '').rsplit('/', 1)[-1],
        题名=plain(item.get('title') or item.get('display_name')),
        作者=authors(item.get('authorships')),
        作者单位=_institutions(item.get('authorships')),
        来源期刊=plain(source.get('display_name'), 200),
        年份=year_of(item.get('publication_year')),
        卷=str(biblio.get('volume') or ''),
        期=str(biblio.get('issue') or ''),
        页码=pages,
        关键词=_keywords(item),
        摘要=_abstract(item.get('abstract_inverted_index')),
        DOI=doi,
        格式='OpenAlex',
        引用次数=item.get('cited_by_count'),
    )


SOURCE = ScholarSource(
    id='openalex',
    label='OpenAlex',
    fetch=fetch,
    note='Open metadata; no key. The citation count is the index’s own, not a live web count.',
)
