"""The real browser's four verbs: search, read one page, act on it, take a screenshot.

The panel has offered 联网搜索 and a provider tool, but a provider's search is a black box that needs
a key, and one page fetch cannot get past a query box or a "load more". These verbs let the assistant
drive the same Chrome the crawler already uses — no key, the user's own network, and a picture the
person can check.

They are open-world reads: the request leaves this machine and the answer is whatever the page said.
The result is bounded (a handful of hits, a capped page) because the point is to ground an answer,
not to paste a site into the transcript. ``browser_act`` is the one mutating verb and says so through
its permission; it still cannot run a script, install anything or approve a form for the user.

Every handler is a thin shell: the work lives in :mod:`services.browser`, which knows nothing about
the assistant. That is also why the imports are inside the handlers — importing Selenium (and, through
the crawler registry, pandas) at module import would cost every process start.
"""

import time

from core.refs import as_bool

from ai.errors import AIError
from ai.tools.shared import _int_arg
from ai.types import ToolSpec
from services.browser.errors import BrowserError

#: Default and bounds for one page's text. The same ceiling the API fetch tool uses.
OPEN_CHARS = 20000
MAX_OPEN_CHARS = 60000


def _deadline() -> float:
    """One tool call's budget, from the account's setting (bounds match the settings schema)."""
    from runtime.settings import get_setting

    try:
        seconds = int(float(get_setting('ai_browser_call_timeout')))
    except (KeyError, TypeError, ValueError):
        seconds = 60
    return time.monotonic() + max(20, min(300, seconds))


def _session(ctx: dict):
    from services.browser import session

    return session.acquire(str((ctx or {}).get('account') or ''), str((ctx or {}).get('conversation_id') or ''))


def _refuse(exc) -> AIError:
    return AIError(exc.key, kind=getattr(exc, 'kind', 'error'), **getattr(exc, 'params', {}))


def tool_browser_search(args: dict, ctx: dict) -> dict:
    """Search with a real Chrome; one engine answers, or the next one is asked with its reason kept."""
    from i18n import get_lang
    from services.browser import search as browser_search

    query = str(args.get('query') or '').strip()
    if not query:
        raise AIError('ai.toolRefused', kind='bad_request', tool='browser_search', reason='query is missing')
    limit = _int_arg(args.get('limit'), 8, 1, 10)
    site = str(args.get('site') or '').strip()
    deadline = _deadline()
    session = _session(ctx)
    with session.lock:
        try:
            return browser_search.run(session, query, limit=limit, site=site, deadline=deadline, lang=get_lang())
        except BrowserError as exc:
            raise _refuse(exc) from exc


def tool_browser_open(args: dict, ctx: dict) -> dict:
    """Open one address and read it; optionally take the picture in the same call."""
    from services.browser import page as browser_page
    from services.browser import shots as browser_shots

    url = str(args.get('url') or '').strip()
    if not url:
        raise AIError('ai.toolRefused', kind='bad_request', tool='browser_open', reason='url is missing')
    max_chars = _int_arg(args.get('max_chars'), OPEN_CHARS, 1000, MAX_OPEN_CHARS)
    deadline = _deadline()
    session = _session(ctx)
    with session.lock:
        try:
            reading = browser_page.visit(session, url, deadline, max_chars=max_chars)
            if as_bool(args.get('screenshot')):
                data, meta = browser_page.screenshot(session)
                shot = browser_shots.save(data, str((ctx or {}).get('account') or ''))
                reading['shot'] = {**meta, **shot, 'url': _shot_url(shot['id'])}
            return reading
        except BrowserError as exc:
            raise _refuse(exc) from exc


def tool_browser_act(args: dict, ctx: dict) -> dict:
    """Click, type, press, scroll, go back or wait — then read wherever the page ended up."""
    from services.browser import page as browser_page

    action = str(args.get('action') or '').strip().lower()
    if not action:
        raise AIError('ai.toolRefused', kind='bad_request', tool='browser_act', reason='action is missing')
    deadline = _deadline()
    session = _session(ctx)
    with session.lock:
        try:
            return browser_page.act(
                session,
                action,
                target=str(args.get('target') or ''),
                value=str(args.get('value') or ''),
                deadline=deadline,
            )
        except BrowserError as exc:
            raise _refuse(exc) from exc


def tool_browser_screenshot(args: dict, ctx: dict) -> dict:
    """One PNG of the page that is open, kept as evidence the user can see."""
    from services.browser import page as browser_page
    from services.browser import shots as browser_shots

    element = args.get('element')
    index = None if element in (None, '') else _int_arg(element, 0, 0, 500)
    account = str((ctx or {}).get('account') or '')
    session = _session(ctx)
    with session.lock:
        try:
            data, meta = browser_page.screenshot(session, full=as_bool(args.get('full')), element=index)
            shot = browser_shots.save(data, account)
            info = browser_page.current(session)
        except BrowserError as exc:
            raise _refuse(exc) from exc
    return {
        'ok': True,
        'shot': {**meta, **shot, 'url': _shot_url(shot['id'])},
        'page': {'url': info.get('url', ''), 'title': info.get('title', '')},
    }


def tool_scholar_search(args: dict, ctx: dict) -> dict:
    """Search the scholarly indices and answer canonical bibliographic rows."""
    from services.browser import scholar

    query = str(args.get('query') or '').strip()
    if not query:
        raise AIError('ai.toolRefused', kind='bad_request', tool='scholar_search', reason='query is missing')
    try:
        return scholar.run(
            query,
            sources=args.get('sources') or (),
            limit=_int_arg(args.get('limit'), 10, 1, 50),
            year_from=_int_arg(args.get('year_from'), 0, 0, 2100),
            deadline=_deadline(),
            account=str((ctx or {}).get('account') or ''),
        )
    except BrowserError as exc:
        raise _refuse(exc) from exc


def tool_scholar_collect(args: dict, ctx: dict) -> dict:
    """Run a literature search again and save the rows as a dataset the canvas can analyse."""
    from services.browser import scholar
    from services.datasets.store import SOURCE_BROWSER

    query = str(args.get('query') or '').strip()
    if not query:
        raise AIError('ai.toolRefused', kind='bad_request', tool='scholar_collect', reason='query is missing')
    name = str(args.get('name') or '').strip()[:80] or query[:80]
    try:
        found = scholar.run(
            query,
            sources=args.get('sources') or (),
            limit=_int_arg(args.get('limit'), 50, 1, 100),
            year_from=_int_arg(args.get('year_from'), 0, 0, 2100),
            deadline=_deadline(),
            account=str((ctx or {}).get('account') or ''),
        )
    except BrowserError as exc:
        raise _refuse(exc) from exc
    if not found.get('count'):
        raise AIError(
            'ai.browserScholarEmpty', kind='not_found', query=query[:80], tried='; '.join(found['tried']) or '—'
        )
    import pandas as pd
    from runtime.stores import register_dataset_result

    frame = pd.DataFrame(found['results'], columns=found['columns'])
    dataset_id, _stored = register_dataset_result(frame, name=name, source=SOURCE_BROWSER)
    return {
        'ok': True,
        'dataset_id': dataset_id,
        'name': name,
        'rows': int(len(frame)),
        'columns': found['columns'],
        'query': query,
        'tried': found['tried'],
    }


def tool_term_lookup(args: dict, ctx: dict) -> dict:
    """One term, its definition from each named source, and how close those sentences are."""
    from services.browser import terms

    term = str(args.get('term') or '').strip()
    if not term:
        raise AIError('ai.toolRefused', kind='bad_request', tool='term_lookup', reason='term is missing')
    deadline = _deadline()
    session = _session(ctx)
    with session.lock:
        try:
            return terms.run(term, sources=args.get('sources') or (), session=session, deadline=deadline)
        except BrowserError as exc:
            raise _refuse(exc) from exc


def tool_browser_collect(args: dict, ctx: dict) -> dict:
    """Read a query's hits (or the URLs given) into a dataset the canvas can analyse."""
    from i18n import get_lang
    from services.browser import collect
    from services.datasets.store import SOURCE_BROWSER

    query = str(args.get('query') or '').strip()
    urls = args.get('urls') if isinstance(args.get('urls'), list) else []
    if not query and not urls:
        raise AIError('ai.browserCollectNoTargets', kind='bad_request')
    name = str(args.get('name') or '').strip()[:80] or query[:80] or '网页语料'
    deadline = _deadline()
    session = _session(ctx)
    with session.lock:
        try:
            found = collect.run(
                session,
                query=query,
                urls=urls,
                limit=_int_arg(args.get('limit'), 5, 1, collect.MAX_PAGES),
                site=str(args.get('site') or '').strip(),
                deadline=deadline,
                lang=get_lang(),
            )
        except BrowserError as exc:
            raise _refuse(exc) from exc
    if not found['count']:
        raise AIError('ai.browserCollectEmpty', kind='not_found', query=query[:80], failed=len(found['failed']))
    import pandas as pd
    from runtime.stores import register_dataset_result

    frame = pd.DataFrame(found['rows'], columns=found['columns'])
    dataset_id, _stored = register_dataset_result(frame, name=name, source=SOURCE_BROWSER)
    return {
        'ok': True,
        'dataset_id': dataset_id,
        'name': name,
        'rows': int(len(frame)),
        'columns': found['columns'],
        'asked': found['asked'],
        'failed': found['failed'],
    }


def tool_browser_sources(args: dict, ctx: dict) -> dict:
    """The pages the visitor actually read, newest first — the evidence behind an answer."""
    from services.browser import ledger

    rows = ledger.read(str((ctx or {}).get('account') or ''), _int_arg(args.get('limit'), 20, 1, 50))
    return {'ok': True, 'count': len(rows), 'sources': rows}


def _shot_url(shot_id: str) -> str:
    return f'/api/ai/ws/browser/shots/{shot_id}'


TOOLS = (
    ToolSpec(
        'browser_search',
        'Search the public web with a real Chrome and return a few hits with titles, links and '
        'snippets. Use it when the provider search is unavailable or the site must answer a person, '
        'not an API. It never reads the pages: call browser_open on a hit. Never for the user’s own data.',
        {
            'type': 'object',
            'properties': {
                'query': {'type': 'string', 'description': 'What to search for, at most 128 characters.'},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 10, 'default': 8},
                'site': {
                    'type': 'string',
                    'description': 'One source id (bing, baidu, google). Omit to use this language’s order.',
                },
            },
            'required': ['query'],
        },
        handler=tool_browser_search,
        permission='read:web',
    ),
    ToolSpec(
        'browser_open',
        'Open one http(s) page in the real browser and read it: title, final address, visible text and '
        'a numbered list of clickable elements. Use it on a search hit or a URL the user gave, one page '
        'per call. Too slow for a page fetch_url already reads, and it never bypasses a login wall.',
        {
            'type': 'object',
            'properties': {
                'url': {'type': 'string', 'description': 'An http(s) URL to open.'},
                'max_chars': {'type': 'integer', 'minimum': 1000, 'maximum': MAX_OPEN_CHARS},
                'screenshot': {
                    'type': 'boolean',
                    'description': 'Also take one viewport screenshot and return its shot id.',
                },
            },
            'required': ['url'],
        },
        handler=tool_browser_open,
        permission='read:web',
    ),
    ToolSpec(
        'browser_act',
        'One interaction with the page that is open: click, type, press, scroll, back or wait. Use it '
        'only when reading was not enough (load more, a cookie banner, a search box); it changes state. '
        'Targets a clickable element by the number browser_open returned — every read renumbers them.',
        {
            'type': 'object',
            'properties': {
                'action': {
                    'type': 'string',
                    'enum': ['click', 'type', 'press', 'scroll', 'back', 'wait'],
                },
                'target': {'type': 'string', 'description': 'Element number from browser_open (click/type/press).'},
                'value': {
                    'type': 'string',
                    'description': 'Text for type; enter/escape/tab for press; seconds or screens for scroll/wait.',
                },
            },
            'required': ['action'],
        },
        handler=tool_browser_act,
        permission='write:web',
    ),
    ToolSpec(
        'browser_screenshot',
        'Take a PNG of the page that is open — the viewport, the whole page, or one numbered element — '
        'and keep it as evidence the user can see and open. Use it when layout or an image matters, or '
        'when the text could not be read. It costs a screenshot, not a model call; never for a page '
        'whose text already answered the question.',
        {
            'type': 'object',
            'properties': {
                'full': {'type': 'boolean', 'description': 'Capture the whole page instead of the viewport.'},
                'element': {'type': 'integer', 'minimum': 0, 'maximum': 500},
            },
        },
        handler=tool_browser_screenshot,
        permission='read:web',
    ),
    ToolSpec(
        'scholar_search',
        'Search the scholarly indices (OpenAlex, Crossref, arXiv, PubMed; 知网 only when you name it '
        'and the user has a saved login) and return bibliographic rows in this product’s own columns: '
        'title, authors, venue, year, DOI, abstract, citations. A DOI or a paper title works as the '
        'query. Metadata only: it never downloads a PDF, and an abstract the index lacks stays blank.',
        {
            'type': 'object',
            'properties': {
                'query': {'type': 'string', 'description': 'A topic, a title or a DOI, at most 200 characters.'},
                'sources': {
                    'type': 'array',
                    'items': {'type': 'string'},
                    'description': 'Ids: openalex, crossref, arxiv, pubmed, cnki. Omit for the keyless four.',
                },
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 10},
                'year_from': {
                    'type': 'integer',
                    'minimum': 0,
                    'maximum': 2100,
                    'description': 'Drop known earlier years.',
                },
            },
            'required': ['query'],
        },
        handler=tool_scholar_search,
        permission='read:web',
    ),
    ToolSpec(
        'scholar_collect',
        'Run a literature search again and SAVE its rows as a dataset (题名/作者/来源期刊/年份/摘要/DOI/格式 …), '
        'so the bibliometric node and the analysis pipeline can read it. Use it when the user asked for '
        'a table or a review corpus. It re-runs the query rather than accepting rows, so a repetition '
        'produces the same table; it writes one dataset and deletes nothing.',
        {
            'type': 'object',
            'properties': {
                'query': {'type': 'string', 'description': 'A topic, a title or a DOI.'},
                'sources': {'type': 'array', 'items': {'type': 'string'}},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100, 'default': 50},
                'year_from': {'type': 'integer', 'minimum': 0, 'maximum': 2100},
                'name': {'type': 'string', 'description': 'Dataset name; defaults to the query.'},
            },
            'required': ['query'],
        },
        handler=tool_scholar_collect,
        permission='write:web',
    ),
    ToolSpec(
        'term_lookup',
        'Look a professional term up and return its definition from each source with the URL to cite '
        '(百度百科 and 中文维基百科 by default; wikipedia_en when the Chinese article is thin). Read both '
        'before repeating one — similarity measures wording overlap only. Not this project’s own '
        'vocabulary; use capability_catalog for that.',
        {
            'type': 'object',
            'properties': {
                'term': {'type': 'string', 'description': 'The term, at most 120 characters.'},
                'sources': {
                    'type': 'array',
                    'items': {'type': 'string'},
                    'description': 'Ids: baike, wikipedia_zh, wikipedia_en. Omit for the Chinese pair.',
                },
            },
            'required': ['term'],
        },
        handler=tool_term_lookup,
        permission='read:web',
    ),
    ToolSpec(
        'browser_collect',
        'Read a search’s top hits (or the URLs given) into ONE dataset with columns 标题/链接/摘要/正文/'
        '来源/抓取时间/正文哈希/字数, so the canvas can tokenise and analyse them. At most eight pages per '
        'call, one page’s text capped; a wall, an empty page or a timeout is reported in `failed`, never '
        'stored as a row. Use browser_open for a single page; a corpus larger than this belongs in a '
        'canvas source node.',
        {
            'type': 'object',
            'properties': {
                'query': {'type': 'string', 'description': 'Search for this and read the top hits.'},
                'urls': {
                    'type': 'array',
                    'items': {'type': 'string'},
                    'description': 'Read these pages instead of searching (at most eight).',
                },
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 8, 'default': 5},
                'site': {'type': 'string', 'description': 'One search source id (bing, baidu, google).'},
                'name': {'type': 'string', 'description': 'Dataset name; defaults to the query.'},
            },
        },
        handler=tool_browser_collect,
        permission='write:web',
    ),
    ToolSpec(
        'browser_sources',
        'List the pages the AI browser actually read most recently — URL, title, fetch time, text length '
        'and the text’s SHA-256, newest first. Use it to cite what you read or to check before claiming a '
        'source. It is not a search: an empty list means nothing has been read yet.',
        {
            'type': 'object',
            'properties': {'limit': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 20}},
        },
        handler=tool_browser_sources,
        permission='read:web',
    ),
)
