"""The two web verbs: a search and one-page fetch, both through DeepSeek's standalone tool APIs.

The panel has always had a 联网搜索 switch and a tool card for ``web_search``; the assistant could not
actually call either, because the provider-native search lives in a transport the harness does not
use. These tools close that gap with the product's own API (``ai.files``), so the switch, the skill
and the tool card now name something real.

They are read-only but **open-world**: the request leaves this machine, and the answer is whatever the
page said. The results are bounded (a handful of hits, a capped page) because the point is to ground
an answer, not to paste a web page into the transcript.
"""

from ai.errors import AIError
from ai.tools.shared import _int_arg
from ai.types import ToolSpec

#: What one fetched page may contribute to a turn. Bigger than any article's lead, smaller than a
#: transcript-sized paste; the cut is reported so the model knows it read only the beginning.
PAGE_CHARS = 20000
#: Snippets per hit. The search API returns whole paragraphs; the first sentences decide relevance.
SNIPPET_CHARS = 400


def tool_web_search(args: dict, ctx: dict) -> dict:
    """Search the web with the account's own key; return titles, links and bounded snippets."""
    from ai import files

    query = str(args.get('query') or '').strip()
    if not query:
        raise AIError('ai.toolRefused', kind='bad_request', tool='web_search', reason='query is missing')
    limit = _int_arg(args.get('limit'), 5, 1, 10)
    found = files.search(str((ctx or {}).get('api_key') or ''), query, count=limit, need_content=False)
    results = []
    for row in (found.get('results') or [])[:limit]:
        item = row if isinstance(row, dict) else {}
        results.append(
            {
                'title': str(item.get('title') or ''),
                'url': str(item.get('url') or item.get('link') or ''),
                'snippet': str(item.get('content') or item.get('snippet') or '')[:SNIPPET_CHARS],
            }
        )
    return {'ok': True, 'query': query, 'results': results, 'count': len(results)}


def tool_fetch_url(args: dict, ctx: dict) -> dict:
    """Read one http(s) page as text. Use it on a hit from ``web_search``, not to browse."""
    from ai import files

    url = str(args.get('url') or '').strip()
    if not url:
        raise AIError('ai.toolRefused', kind='bad_request', tool='fetch_url', reason='url is missing')
    page = files.fetch(str((ctx or {}).get('api_key') or ''), url)
    content = str(page.get('content') or '')
    return {
        'ok': True,
        'url': url,
        'title': str(page.get('title') or ''),
        'content': content[:PAGE_CHARS],
        'truncated': len(content) > PAGE_CHARS,
    }


TOOLS = (
    ToolSpec(
        'web_search',
        'Search the public web and return a few hits with titles, links and snippets. Use it for '
        'current facts, public rules and literature leads; never for the user’s own data (a dataset '
        'or run read is cheaper and exact). One call answers one question.',
        {
            'type': 'object',
            'properties': {
                'query': {'type': 'string', 'description': 'What to search for, at most 128 characters.'},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 10, 'default': 5},
            },
            'required': ['query'],
        },
        handler=tool_web_search,
        permission='read:web',
    ),
    ToolSpec(
        'fetch_url',
        'Fetch one http(s) page as plain text. Use it on a link web_search returned, when the snippet '
        'is not enough; the first 20,000 characters are returned and the cut is reported.',
        {
            'type': 'object',
            'properties': {'url': {'type': 'string', 'description': 'An http(s) URL to read.'}},
            'required': ['url'],
        },
        handler=tool_fetch_url,
        permission='read:web',
    ),
)
