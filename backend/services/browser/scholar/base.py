"""One scholarly source per file: how to ask it, and how its answer maps to this product's columns.

The records are the SAME table the upload panel and the CNKI crawler produce
(``services.biblio.importer.BASE_COLUMNS``), so a table the assistant searched is usable by the
bibliometric node without a converter. That is the whole reason this package normalizes instead of
returning a source's own JSON: a second record shape would be a second analysis path.

A source may speak HTTP or reuse a measured crawler. The runner does not care which: it hands every
source the same five facts (query, limit, year floor, deadline, account) and expects rows back. A
source that cannot answer raises :class:`~services.browser.errors.BrowserError` with its own key and
is recorded in ``tried`` — never a silent empty list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: The canonical columns, in the order the importer writes them. A source fills what it has and leaves
#: the rest blank; a column nobody fills is still present so two sources can be concatenated.
CANONICAL = (
    '记录ID',
    '题名',
    '作者',
    '作者单位',
    '来源期刊',
    '年份',
    '卷',
    '期',
    '页码',
    '关键词',
    '摘要',
    '参考文献',
    'DOI',
    '格式',
)

#: Columns only some sources carry. Added to the frame only when a row actually has one.
OPTIONAL = ('引用次数',)


@dataclass(frozen=True)
class ScholarSource:
    """How one source answers a query.

    ``fetch(query, limit, year_from, deadline, account)`` returns a list of canonical rows. It must
    bound itself: ``limit`` is a ceiling the caller already clamped, and a source that ignores it is a
    source that spends the user's quota on a page nobody reads.
    """

    id: str
    label: str
    fetch: object
    note: str = ''


def row(**cells) -> dict:
    """One canonical row: every column present, blanks where the source has nothing."""
    out = {name: '' for name in CANONICAL}
    for key, value in cells.items():
        if key in out:
            out[key] = '' if value is None else str(value)
        elif key in OPTIONAL and value not in (None, ''):
            out[key] = str(value)
    return out


def authors(items) -> str:
    """A source's author list as one searchable string (``A; B; C``)."""
    names = []
    for item in items or ():
        name = ''
        if isinstance(item, dict):
            name = (
                str(item.get('display_name') or '')
                or str(item.get('name') or '')
                or _person(item.get('family'), item.get('given'))
                or str(item.get('literal') or '')
            )
        else:
            name = str(item or '')
        name = name.strip()
        if name and name not in names:
            names.append(name)
    return '; '.join(names[:20])


def _person(family, given) -> str:
    last = str(family or '').strip()
    first = str(given or '').strip()
    return f'{last}, {first}' if last and first else last or first


def year_of(value) -> str:
    """A four-digit year from a number, a string or a date-parts list."""
    if isinstance(value, (list, tuple)) and value:
        value = value[0]
        if isinstance(value, (list, tuple)) and value:
            value = value[0]
    match = re.search(r'(?:19|20)\d{2}', str(value or ''))
    return match.group(0) if match else ''


def key_of(record: dict) -> str:
    """The dedupe key: the DOI, or the folded title when there is no DOI."""
    doi = str(record.get('DOI') or '').strip().lower()
    if doi:
        return 'doi:' + doi
    title = re.sub(r'[^a-z0-9\u4e00-\u9fff]+', '', str(record.get('题名') or '').lower())
    return 'title:' + title if title else ''
