"""Plugin packs: validated, installed once, and only a skill pack actually reaches the harness."""

from __future__ import annotations

import pytest
from ai_host.harness import plugins
from ai_host.store import Store

pytestmark = pytest.mark.unit


def _manifest(**overrides):
    payload = {
        'id': 'com.acme.pack',
        'name': 'Acme',
        'version': '1.0.0',
        'kind': 'skill-pack',
        'api': 1,
        'permissions': [],
        'skills': [
            {
                'id': 'acme_skill',
                'name': 'Acme 技能',
                'description': '一份测试技能',
                'prompt': '做点事',
                'tools': ['dataset_query'],
            }
        ],
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def store(tmp_path):
    return Store(str(tmp_path / 'ai.db'))


def test_a_skill_pack_installs_and_reaches_the_overlay(store):
    row = plugins.install(store, _manifest(), 'a1')
    assert row['enabled'] is True and row['activation'] == 'active'
    assert [item['id'] for item in plugins.list_installed(store)] == ['com.acme.pack']
    overlay = plugins.skill_overlay(store, 'a1')
    assert overlay['acme_skill'].prompt == '做点事'
    assert overlay['acme_skill'].tools == ('dataset_query',)

    plugins.toggle(store, 'com.acme.pack', 'a1', False)
    assert plugins.skill_overlay(store, 'a1') == {}
    assert plugins.uninstall(store, 'com.acme.pack') is True
    assert plugins.list_installed(store) == []


def test_a_duplicate_or_a_builtin_collision_is_refused_by_name(store):
    plugins.install(store, _manifest(), 'a1')
    with pytest.raises(Exception) as duplicate:
        plugins.install(store, _manifest(), 'a1')
    assert 'plugin.duplicate' in str(duplicate.value)

    collision = _manifest(id='com.acme.other', skills=[{'id': 'workflow', 'prompt': 'x'}])
    with pytest.raises(Exception) as conflict:
        plugins.install(store, collision, 'a1')
    assert 'plugin.builtinConflict' in str(conflict.value)


def test_a_provider_or_code_pack_is_refused_instead_of_pretending_it_is_active(store):
    with pytest.raises(Exception) as refused:
        plugins.install(store, _manifest(kind='provider-pack', permissions=['provider:custom'], skills=[]), 'a1')
    assert 'plugin.kindUnsupported' in str(refused.value)
    with pytest.raises(Exception) as code:
        plugins.install(store, _manifest(kind='code', permissions=['code:execute'], skills=[]), 'a1')
    assert 'plugin.kindUnsupported' in str(code.value)
    assert plugins.list_installed(store) == []


def _tool_pack(**overrides):
    payload = {
        'id': 'com.acme.tools',
        'name': 'Acme tools',
        'version': '1.0.0',
        'kind': 'tool-pack',
        'permissions': ['net:http'],
        'tools': [
            {
                'name': 'acme_ping',
                'description': 'Ping the Acme API.',
                'url': 'https://api.acme.com/ping',
                'allowed_hosts': ['api.acme.com'],
                'method': 'GET',
                'parameters': {'type': 'object', 'properties': {'q': {'type': 'string'}}},
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_a_tool_pack_reaches_a_turn_and_toggling_it_removes_the_tool(store):
    plugins.install(store, _tool_pack(), 'a1')
    overlay = plugins.tool_overlay(store, 'a1')
    assert set(overlay) == {'acme_ping'}
    spec = overlay['acme_ping']
    assert spec.builtin is False and spec.permission == 'net:http'
    assert spec.parameters['properties'] == {'q': {'type': 'string'}}

    plugins.toggle(store, 'com.acme.tools', 'a1', False)
    assert plugins.tool_overlay(store, 'a1') == {}
    plugins.uninstall(store, 'com.acme.tools')
    assert plugins.list_installed(store) == []


def test_a_tool_name_that_shadows_a_product_tool_or_a_sibling_is_refused(store):
    shadow = _tool_pack(tools=[{**_tool_pack()['tools'][0], 'name': 'dataset_peek'}])
    with pytest.raises(Exception) as refused:
        plugins.install(store, shadow, 'a1')
    assert 'plugin.builtinConflict' in str(refused.value)

    plugins.install(store, _tool_pack(), 'a1')
    twin = _tool_pack(id='com.acme.twin', tools=[_tool_pack()['tools'][0]])
    with pytest.raises(Exception) as sibling:
        plugins.install(store, twin, 'a1')
    assert 'plugin.builtinConflict' in str(sibling.value)


def test_a_tool_entry_must_name_its_hosts_and_keep_secrets_out_of_the_manifest(store):
    from extensions.manifest import validate_manifest

    off_host = _tool_pack(tools=[{**_tool_pack()['tools'][0], 'allowed_hosts': ['other.example']}])
    with pytest.raises(ValueError) as refused:
        validate_manifest(off_host)
    assert 'allowed_hosts' in str(refused.value)

    literal_secret = _tool_pack(tools=[{**_tool_pack()['tools'][0], 'headers': {'X-Api-Key': 'sk-literal'}}])
    with pytest.raises(ValueError) as secret:
        validate_manifest(literal_secret)
    assert 'env:NAME' in str(secret.value)


def test_a_remote_mcp_pack_discovers_its_tools_at_install(store, monkeypatch):
    from ai import mcp_client

    discovered = [
        {'name': 'acme_lookup', 'description': 'Look up a record', 'inputSchema': {'type': 'object', 'properties': {}}}
    ]
    monkeypatch.setattr(mcp_client, 'list_tools', lambda url, timeout=20: discovered)
    calls = []
    monkeypatch.setattr(
        mcp_client, 'call_tool', lambda url, name, args, timeout=60: calls.append((url, name, args)) or {'ok': True}
    )
    payload = {
        'id': 'com.acme.mcp',
        'name': 'Acme MCP',
        'version': '1.0.0',
        'kind': 'mcp-server',
        'api': 1,
        'permissions': ['net:http'],
        'url': 'https://mcp.acme.com/mcp',
    }
    row = plugins.install(store, payload, 'a1')
    assert row['enabled'] is True and len(row['mcp_tools']) == 1
    overlay = plugins.tool_overlay(store, 'a1')
    assert set(overlay) == {'acme_lookup'}
    assert overlay['acme_lookup'].handler({'q': 1}, {}) == {'ok': True}
    assert calls == [('https://mcp.acme.com/mcp', 'acme_lookup', {'q': 1})]


def test_an_unreachable_remote_mcp_server_is_refused_and_not_stored(store, monkeypatch):
    from ai import mcp_client

    def boom(url, timeout=20):
        raise RuntimeError('connection refused')

    monkeypatch.setattr(mcp_client, 'list_tools', boom)
    payload = {
        'id': 'com.acme.mcp',
        'name': 'Acme MCP',
        'version': '1.0.0',
        'kind': 'mcp-server',
        'api': 1,
        'permissions': ['net:http'],
        'url': 'https://mcp.acme.com/mcp',
    }
    with pytest.raises(Exception) as refused:
        plugins.install(store, payload, 'a1')
    assert 'plugin.mcpUnreachable' in str(refused.value)
    assert plugins.list_installed(store) == []
