"""One search engine per file: its address, how to ask it, and where its results live.

This is the same rule the crawl platforms follow, one level smaller. The shared searcher knows how to
open a page, judge it, and bound the answer; it must not know that Bing nests a result under
``li.b_algo`` and Baidu under ``.c-container``. When a site re-skins itself the fix is one file, and
the failure it produces is a named "this page no longer parses" rather than a silent zero.

``query_url`` takes ``(query, count)``. ``results_js`` returns ``[{title, url, snippet}]`` from the
page that is open. ``empty_js`` answers True only when the site itself says it found nothing — the
difference between "no results" and "we could not read the results" is the whole reason this field
exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote_plus


@dataclass(frozen=True)
class SearchSite:
    """How to ask one site a question and read its answer."""

    id: str
    label: str
    #: ``(query, count) -> url``. Count is a hint; a site that ignores it is still a valid source.
    query_url: object
    #: JS run on the result page, returning a list of ``{title, url, snippet}``.
    results_js: str
    #: JS that is truthy when the site *attested* an empty result set.
    empty_js: str = ''
    #: One sentence the model may repeat when this source misbehaves.
    note: str = ''


def encoded(query: str) -> str:
    return quote_plus(str(query or '').strip())
