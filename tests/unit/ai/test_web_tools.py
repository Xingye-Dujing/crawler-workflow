"""The web tools: results are bounded, a missing argument is named, and the operation says open-world."""

from __future__ import annotations

import pytest
from ai.errors import AIError

pytestmark = pytest.mark.unit


def test_a_search_maps_hits_and_bounds_the_snippet(monkeypatch):
    from ai import files
    from ai.tools import web

    calls = {}

    def fake_search(api_key, query, **kwargs):
        calls.update({'key': api_key, 'query': query, 'count': kwargs.get('count')})
        return {'results': [{'title': 'A', 'url': 'https://a', 'content': 'x' * 900}, {'title': 'B', 'url': 'b'}]}

    monkeypatch.setattr(files, 'search', fake_search)
    got = web.tool_web_search({'query': 'topic', 'limit': '2 hits'}, {'api_key': 'k'})

    assert calls == {'key': 'k', 'query': 'topic', 'count': 2}
    assert got['count'] == 2
    assert got['results'][0] == {'title': 'A', 'url': 'https://a', 'snippet': 'x' * web.SNIPPET_CHARS}
    assert got['results'][1]['url'] == 'b'


def test_a_search_without_a_query_is_refused():
    from ai.tools import web

    with pytest.raises(AIError) as refused:
        web.tool_web_search({}, {'api_key': 'k'})
    assert refused.value.key == 'ai.toolRefused'


def test_a_fetch_reports_the_cut_it_made(monkeypatch):
    from ai import files
    from ai.tools import web

    monkeypatch.setattr(files, 'fetch', lambda key, url: {'title': 'T', 'content': 'x' * (web.PAGE_CHARS + 1)})
    got = web.tool_fetch_url({'url': 'https://example.com/a'}, {'api_key': 'k'})

    assert got['content'] == 'x' * web.PAGE_CHARS
    assert got['truncated'] is True and got['title'] == 'T'


def test_a_short_page_is_not_flagged_as_cut(monkeypatch):
    from ai import files
    from ai.tools import web

    monkeypatch.setattr(files, 'fetch', lambda key, url: {'title': '', 'content': 'short'})
    got = web.tool_fetch_url({'url': 'https://example.com/a'}, {'api_key': 'k'})
    assert got['truncated'] is False


def test_both_verbs_project_as_open_world_read_operations():
    """A host sees them as reads that leave the machine — never as a local project read."""
    from capabilities_kernel import operations
    from surfaces import tool_operations

    tool_operations.register_tool_operations()
    for operation_id in ('web.search', 'web.fetch'):
        operation = operations.get(operation_id)
        assert operation is not None, operation_id
        assert operation.annotations['readOnlyHint'] is True
        assert operation.annotations['openWorldHint'] is True
