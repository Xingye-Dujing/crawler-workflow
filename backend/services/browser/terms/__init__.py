"""Term lookup across the sources this build has evidence for.

Two sources answer by default, because a definition is only worth quoting when a second one can be put
beside it: 百度百科 for the Chinese term the user typed, 中文维基百科 as the independent check (English
Wikipedia is opt-in for terms with no Chinese article). The BAIDU entry needs the real browser; the
Wikipedia ones are the API.

``similarity`` is a measurement, not a verdict: the Jaccard overlap of character bigrams between the
first two definitions. Two definitions wording the same idea differently can score low, so the number
tells the reader whether the sentences are close, and never replaces reading them.
"""

from __future__ import annotations

from services.browser.errors import BrowserError
from services.browser.terms import baike, wikipedia

MODULES = (baike, wikipedia)

SOURCES = {source.id: source for module in MODULES for source in module.SOURCES}

#: What ``sources`` means when the caller names none.
DEFAULT = ('baike', 'wikipedia_zh')

MAX_TERM = 120


def _term(value) -> str:
    text = str(value or '').strip()
    if not text:
        raise BrowserError('ai.toolRefused', kind='bad_request', tool='term_lookup', reason='term is missing')
    if len(text) > MAX_TERM:
        raise BrowserError('ai.browserTermQuery', kind='bad_request', limit=MAX_TERM)
    return text


def _ids(sources) -> tuple:
    if isinstance(sources, str):
        sources = [sources]
    wanted = tuple(str(item or '').strip().lower() for item in (sources or ()) if str(item or '').strip())
    if not wanted:
        return DEFAULT
    unknown = [item for item in wanted if item not in SOURCES]
    if unknown:
        raise BrowserError('ai.browserTermUnknown', kind='bad_request', source=', '.join(unknown[:4]))
    return wanted


def run(term: str, *, sources=(), session, deadline: float) -> dict:
    text = _term(term)
    entries: list[dict] = []
    tried: list[str] = []
    for source_id in _ids(sources):
        source = SOURCES[source_id]
        try:
            entry = source.fetch(text, session, deadline)
        except BrowserError as exc:
            tried.append(f'{source_id}: {exc.key}')
            continue
        if not entry:
            tried.append(f'{source_id}: no entry')
            continue
        entries.append({**entry, 'source': source_id})
    if not entries:
        raise BrowserError('ai.browserTermMissing', kind='not_found', term=text, tried='; '.join(tried) or '—')
    return {
        'ok': True,
        'term': text,
        'count': len(entries),
        'definitions': entries,
        'similarity': similarity(entries),
        'tried': tried,
        'note': 'Read both definitions; a lower similarity is a prompt to compare, not proof either is wrong.',
    }


def _bigrams(text: str) -> set:
    value = ''.join(ch for ch in str(text or '') if not ch.isspace())
    return {value[index : index + 2] for index in range(0, max(0, len(value) - 1))}


def similarity(entries: list) -> float | None:
    """Character-bigram Jaccard overlap of the first two definitions, rounded to two places."""
    if len(entries) < 2:
        return None
    first = _bigrams(entries[0].get('definition'))
    second = _bigrams(entries[1].get('definition'))
    if not first or not second:
        return None
    return round(len(first & second) / len(first | second), 2)
