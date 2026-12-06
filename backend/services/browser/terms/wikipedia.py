"""Wikipedia (Chinese and English) through the MediaWiki API: the lead section as plain text.

Documented API (``/w/api.php``): ``action=query&prop=extracts&explaintext=1&exintro=1&redirects=1``
answers ``query.pages``; a page carries ``missing`` when the title is not an article, and ``extract``
with the intro otherwise. Both are answered without a key and without rendering the page, which is why
this source needs no browser.

Two language editions are two sources on purpose: a Chinese term often has a shorter or absent Chinese
article, and the English lead is then the honest cross-check rather than a machine translation this
product cannot vouch for.
"""

from urllib.parse import quote

from services.browser import http
from services.browser.terms.base import TermSource
from services.browser.text import plain


def _fetch_for(source_id: str, label: str, host: str, language: str):
    def fetch(term: str, _session, _deadline):
        text = str(term or '').strip()
        if not text:
            return None
        params = {
            'action': 'query',
            'prop': 'extracts',
            'explaintext': 1,
            'exintro': 1,
            'redirects': 1,
            'format': 'json',
            'titles': text,
        }
        if language == 'zh':
            params['variant'] = 'zh-cn'
        payload = http.json_of('wikipedia', f'https://{host}/w/api.php', params)
        pages = ((payload.get('query') or {}).get('pages')) or {}
        for page in pages.values():
            if not isinstance(page, dict) or 'missing' in page:
                continue
            extract = plain(page.get('extract'), 2000)
            if not extract:
                continue
            title = str(page.get('title') or text)
            return {
                'source': source_id,
                'label': label,
                'title': title,
                'url': f'https://{host}/wiki/{quote(title.replace(" ", "_"))}',
                'definition': extract,
            }
        return None

    return fetch


SOURCE_ZH = TermSource(
    id='wikipedia_zh',
    label='中文维基百科',
    fetch=_fetch_for('wikipedia_zh', '中文维基百科', 'zh.wikipedia.org', 'zh'),
    note='Crowd-written; the lead is a starting point, and the article’s references are the citations.',
)

SOURCE_EN = TermSource(
    id='wikipedia_en',
    label='English Wikipedia',
    fetch=_fetch_for('wikipedia_en', 'English Wikipedia', 'en.wikipedia.org', 'en'),
    language='en',
    note='English lead; useful when the Chinese article is thin, but it is not a translation of it.',
)

SOURCES = (SOURCE_ZH, SOURCE_EN)
