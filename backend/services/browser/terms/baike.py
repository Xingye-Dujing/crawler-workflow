"""Baidu Baike: the article lead, read from the page's own description meta tag.

Measured on 2026-12-06 against ``/item/准社会交往``: the entry is server-rendered, ``<title>`` is
``<term>_百度百科``, and ``<meta name="description">`` carries the lead paragraph verbatim (the same
sentence the page shows under the title). That tag is chosen over a CSS class on purpose — Baidu
re-skins its lemma markup often, while the meta description is what it publishes for links and search
engines. An entry Baidu has not written answers a creation/search page instead, which is detected by
its own wording rather than by a selector.
"""

from urllib.parse import quote

from services.browser.terms.base import TermSource

ENDPOINT = 'https://baike.baidu.com/item/'

#: Wording the site uses instead of a lemma (measured on the "not created" page family).
_MISSING = ('尚未收录', '欢迎创建', '创建词条', '暂无此词条')


def fetch(term: str, session, deadline: float):
    from services.browser import page

    text = str(term or '').strip()
    if not text:
        return None
    page.navigate(session, ENDPOINT + quote(text), deadline)
    info = page.current(session)
    if info.get('verdict') != 'ok':
        return None
    title = str(info.get('title') or '')
    if '百度百科' not in title:
        return None
    definition = str(
        session.driver.execute_script(
            "var m = document.querySelector('meta[name=description]'); return m ? m.content : '';"
        )
        or ''
    ).strip()
    if not definition or any(mark in definition for mark in _MISSING):
        return None
    if any(mark in str(info.get('text') or '')[:400] for mark in _MISSING):
        return None
    return {
        'source': 'baike',
        'label': '百度百科',
        'title': title.replace('_百度百科', '').strip(),
        'url': str(info.get('url') or ''),
        'definition': definition[:2000],
    }


SOURCE = TermSource(
    id='baike',
    label='百度百科',
    fetch=fetch,
    note='Community-edited: useful for a first definition, not a citable authority for a paper.',
)

SOURCES = (SOURCE,)
