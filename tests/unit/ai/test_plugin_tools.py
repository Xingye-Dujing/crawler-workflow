"""Declarative HTTP tools: the three rules that keep a pack from becoming an open proxy.

The manifest validation is exercised through install (``test_harness_plugins``); this file pins the
call-time behaviour — allowed hosts, environment-held secrets, and a bounded answer.
"""

from __future__ import annotations

import pytest
from ai import plugin_tools
from ai.errors import AIError

pytestmark = pytest.mark.unit

ENTRY = {
    'name': 'acme_ping',
    'description': 'Ping the Acme API.',
    'url': 'https://api.acme.com/ping',
    'allowed_hosts': ['api.acme.com'],
    'method': 'GET',
    'timeout': 10,
}


class _Response:
    def __init__(self, text: str, status: int = 200, content_type: str = 'application/json'):
        self.text = text
        self.status_code = status
        self.headers = {'Content-Type': content_type}
        self.ok = 200 <= status < 300


def test_a_url_outside_the_declared_hosts_is_refused_before_a_request(monkeypatch):
    called = []
    monkeypatch.setattr('requests.request', lambda *a, **k: called.append(a) or _Response('{}'))
    with pytest.raises(AIError) as refused:
        plugin_tools.call({**ENTRY, 'url': 'https://evil.example/ping'}, {})
    assert refused.value.key == 'ai.pluginHostRefused'
    assert called == [], 'a foreign host must never be dialled'


def test_a_get_sends_the_arguments_as_query_and_parses_json(monkeypatch):
    seen = {}

    def fake(method, url, **kwargs):
        seen.update({'method': method, 'url': url, **kwargs})
        return _Response('{"items": [1, 2]}')

    monkeypatch.setattr('requests.request', fake)
    result = plugin_tools.call(ENTRY, {'q': 'x'})
    assert seen['method'] == 'GET' and seen['params'] == {'q': 'x'}
    assert seen['allow_redirects'] is False
    assert result == {'ok': True, 'status': 200, 'data': {'items': [1, 2]}, 'truncated': False}


def test_a_post_sends_the_arguments_as_a_json_body(monkeypatch):
    seen = {}

    def fake(method, url, **kwargs):
        seen.update({'method': method, **kwargs})
        return _Response('{"ok": true}')

    monkeypatch.setattr('requests.request', fake)
    plugin_tools.call({**ENTRY, 'method': 'POST'}, {'name': 'a'})
    assert seen['method'] == 'POST' and seen['json'] == {'name': 'a'}


def test_a_large_answer_is_cut_and_says_so(monkeypatch):
    monkeypatch.setattr('requests.request', lambda *a, **k: _Response('x' * 5000, content_type='text/plain'))
    result = plugin_tools.call(ENTRY, {})
    assert result['truncated'] is True
    assert len(result['data']) == plugin_tools.MAX_CHARS


def test_a_header_may_only_read_a_secret_from_the_environment(monkeypatch):
    monkeypatch.delenv('ACME_KEY', raising=False)
    with pytest.raises(AIError) as missing:
        plugin_tools.call({**ENTRY, 'headers': {'X-Api-Key': 'env:ACME_KEY'}}, {})
    assert missing.value.key == 'ai.pluginSecretMissing'

    seen = {}
    monkeypatch.setenv('ACME_KEY', 'sk-test')
    monkeypatch.setattr('requests.request', lambda method, url, **kwargs: seen.update(kwargs) or _Response('{}'))
    plugin_tools.call({**ENTRY, 'headers': {'X-Api-Key': 'env:ACME_KEY'}}, {})
    assert seen['headers']['X-Api-Key'] == 'sk-test'


def test_a_transport_failure_is_named_not_raised_raw(monkeypatch):
    import requests

    def boom(*_a, **_k):
        raise requests.ConnectionError('dns failure')

    monkeypatch.setattr('requests.request', boom)
    with pytest.raises(AIError) as refused:
        plugin_tools.call(ENTRY, {})
    assert refused.value.key == 'ai.pluginNetwork'


def test_the_spec_is_marked_as_a_plugin_tool():
    spec = plugin_tools.build(ENTRY)
    assert spec.name == 'acme_ping'
    assert spec.builtin is False
    assert spec.permission == 'net:http'
    assert spec.schema()['input_schema'] == {'type': 'object', 'properties': {}}
