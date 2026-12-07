"""Plugin packs: validated, installed once, and only a skill pack actually reaches the harness."""

from __future__ import annotations

import pytest
from ai_host.harness import plugins
from ai_host.store import Store

pytestmark = pytest.mark.unit

#: A real account id: the plugin ledger is an account file, and ``paths`` refuses a fake segment.
ACCOUNT = 'u_0123456789ab'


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
    from services.plugins import ledger

    ledger.path(ACCOUNT).unlink(missing_ok=True)
    yield Store(str(tmp_path / 'ai.db'))
    ledger.path(ACCOUNT).unlink(missing_ok=True)


def test_a_skill_pack_installs_and_reaches_the_overlay(store):
    row = plugins.install(store, _manifest(), ACCOUNT)
    assert row['enabled'] is True and row['activation'] == 'active'
    assert [item['id'] for item in plugins.list_installed(store, ACCOUNT)] == ['com.acme.pack']
    overlay = plugins.skill_overlay(store, ACCOUNT)
    assert overlay['acme_skill'].prompt == '做点事'
    assert overlay['acme_skill'].tools == ('dataset_query',)

    plugins.toggle(store, 'com.acme.pack', ACCOUNT, False)
    assert plugins.skill_overlay(store, ACCOUNT) == {}
    assert plugins.uninstall(store, 'com.acme.pack', ACCOUNT) is True
    assert plugins.list_installed(store, ACCOUNT) == []


def test_a_duplicate_or_a_builtin_collision_is_refused_by_name(store):
    plugins.install(store, _manifest(), ACCOUNT)
    with pytest.raises(Exception) as duplicate:
        plugins.install(store, _manifest(), ACCOUNT)
    assert 'plugin.duplicate' in str(duplicate.value)

    collision = _manifest(id='com.acme.other', skills=[{'id': 'workflow', 'prompt': 'x'}])
    with pytest.raises(Exception) as conflict:
        plugins.install(store, collision, ACCOUNT)
    assert 'plugin.builtinConflict' in str(conflict.value)


def _code_entry(root):
    root.mkdir(parents=True, exist_ok=True)
    (root / 'plugin.py').write_text(
        'def register(registry):\n'
        '    registry.add_tool("code_echo", "Echo the arguments.", {"type": "object", "properties": {}},'
        ' lambda args, _ctx: {"ok": True, "args": args})\n',
        encoding='utf-8',
    )


def _code_pack(**overrides):
    payload = {
        'id': 'com.acme.code',
        'name': 'Acme code',
        'version': '1.0.0',
        'kind': 'code',
        'api': 1,
        'permissions': ['code:execute'],
        'entry': 'plugin.py',
    }
    payload.update(overrides)
    return payload


def test_a_local_code_plugin_is_loaded_into_the_overlays_and_reversed(store, tmp_path, monkeypatch):
    from services.plugins import code as code_plugins

    root = tmp_path / 'ai_plugins'
    _code_entry(root)
    monkeypatch.setattr(code_plugins, 'root_for', lambda account: root)

    plugins.install(store, _code_pack(), ACCOUNT)
    overlay = plugins.tool_overlay(store, ACCOUNT)
    assert 'code_echo' in overlay and overlay['code_echo'].builtin is False
    assert overlay['code_echo'].handler({'q': 1}, {}) == {'ok': True, 'args': {'q': 1}}

    plugins.toggle(store, 'com.acme.code', ACCOUNT, False)
    assert plugins.tool_overlay(store, ACCOUNT) == {}


def test_a_code_plugin_is_refused_on_a_cloud_host(store, tmp_path, monkeypatch):
    from core.config import Config

    from services.plugins import code as code_plugins

    root = tmp_path / 'ai_plugins'
    _code_entry(root)
    monkeypatch.setattr(code_plugins, 'root_for', lambda account: root)
    monkeypatch.setattr(Config, 'CLOUD_MODE', True)

    with pytest.raises(Exception) as refused:
        plugins.install(store, _code_pack(), ACCOUNT)
    assert 'plugin.codeCloudRefused' in str(refused.value)
    assert plugins.list_installed(store, ACCOUNT) == []


def test_a_broken_or_missing_code_entry_is_refused_by_name(store, tmp_path, monkeypatch):
    from extensions.manifest import validate_manifest

    from services.plugins import code as code_plugins

    root = tmp_path / 'ai_plugins'
    root.mkdir()
    monkeypatch.setattr(code_plugins, 'root_for', lambda account: root)

    with pytest.raises(Exception) as missing:
        plugins.install(store, _code_pack(), ACCOUNT)
    assert 'plugin.codeFailed' in str(missing.value)

    with pytest.raises(ValueError) as traversal:
        validate_manifest(_code_pack(entry='../escape.py'))
    assert 'entry' in str(traversal.value)


def _provider_pack(**overrides):
    payload = {
        'id': 'com.acme.provider',
        'name': 'Acme provider',
        'version': '1.0.0',
        'kind': 'provider-pack',
        'api': 1,
        'permissions': ['provider:custom'],
        'providers': [
            {
                'id': 'acme',
                'name': 'Acme AI',
                'description': 'An OpenAI-compatible endpoint.',
                'base_url': 'https://api.acme.com/v1/chat/completions',
                'requires_key': True,
                'capabilities': ['tools', 'thinking'],
                'models': [
                    {'id': 'acme-large', 'label': 'Acme Large', 'max_context': 128000, 'capabilities': ['tools']}
                ],
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_a_provider_pack_is_resolved_per_account_and_reversed_by_disable(store):
    plugins.install(store, _provider_pack(), ACCOUNT)
    provider = plugins.provider_for(store, 'acme', ACCOUNT)
    assert provider is not None
    assert provider.spec.label == 'Acme AI'
    assert provider.spec.base_url == 'https://api.acme.com/v1/chat/completions'
    assert provider.spec.models[0].id == 'acme-large'
    assert provider.spec.supports('thinking')
    assert plugins.provider_for(store, 'deepseek', ACCOUNT) is None, 'a product provider is the catalog’s answer'

    plugins.toggle(store, 'com.acme.provider', ACCOUNT, False)
    assert plugins.provider_for(store, 'acme', ACCOUNT) is None
    plugins.toggle(store, 'com.acme.provider', ACCOUNT, True)
    assert plugins.provider_for(store, 'acme', ACCOUNT) is not None
    plugins.uninstall(store, 'com.acme.provider', ACCOUNT)
    assert plugins.provider_for(store, 'acme', ACCOUNT) is None


def test_a_provider_id_that_shadows_a_product_or_a_sibling_is_refused(store):
    shadow = _provider_pack(providers=[{**_provider_pack()['providers'][0], 'id': 'deepseek'}])
    with pytest.raises(Exception) as refused:
        plugins.install(store, shadow, ACCOUNT)
    assert 'plugin.builtinConflict' in str(refused.value)

    plugins.install(store, _provider_pack(), ACCOUNT)
    twin = _provider_pack(id='com.acme.twin')
    with pytest.raises(Exception) as sibling:
        plugins.install(store, twin, ACCOUNT)
    assert 'plugin.builtinConflict' in str(sibling.value)


def test_a_provider_entry_must_declare_a_real_endpoint_and_known_promises(store):
    from extensions.manifest import validate_manifest

    bad_url = _provider_pack(providers=[{**_provider_pack()['providers'][0], 'base_url': 'ftp://api.acme.com'}])
    with pytest.raises(ValueError) as refused:
        validate_manifest(bad_url)
    assert 'base_url' in str(refused.value)

    bad_capability = _provider_pack(providers=[{**_provider_pack()['providers'][0], 'capabilities': ['telepathy']}])
    with pytest.raises(ValueError) as capability:
        validate_manifest(bad_capability)
    assert 'capabilities' in str(capability.value)

    no_models = _provider_pack(providers=[{**_provider_pack()['providers'][0], 'models': []}])
    with pytest.raises(ValueError) as models:
        validate_manifest(no_models)
    assert 'model' in str(models.value)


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
    plugins.install(store, _tool_pack(), ACCOUNT)
    overlay = plugins.tool_overlay(store, ACCOUNT)
    assert set(overlay) == {'acme_ping'}
    spec = overlay['acme_ping']
    assert spec.builtin is False and spec.permission == 'net:http'
    assert spec.parameters['properties'] == {'q': {'type': 'string'}}

    plugins.toggle(store, 'com.acme.tools', ACCOUNT, False)
    assert plugins.tool_overlay(store, ACCOUNT) == {}
    plugins.uninstall(store, 'com.acme.tools', ACCOUNT)
    assert plugins.list_installed(store, ACCOUNT) == []


def test_a_tool_name_that_shadows_a_product_tool_or_a_sibling_is_refused(store):
    shadow = _tool_pack(tools=[{**_tool_pack()['tools'][0], 'name': 'dataset_peek'}])
    with pytest.raises(Exception) as refused:
        plugins.install(store, shadow, ACCOUNT)
    assert 'plugin.builtinConflict' in str(refused.value)

    plugins.install(store, _tool_pack(), ACCOUNT)
    twin = _tool_pack(id='com.acme.twin', tools=[_tool_pack()['tools'][0]])
    with pytest.raises(Exception) as sibling:
        plugins.install(store, twin, ACCOUNT)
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
    row = plugins.install(store, payload, ACCOUNT)
    assert row['enabled'] is True and len(row['mcp_tools']) == 1
    overlay = plugins.tool_overlay(store, ACCOUNT)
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
        plugins.install(store, payload, ACCOUNT)
    assert 'plugin.mcpUnreachable' in str(refused.value)
    assert plugins.list_installed(store, ACCOUNT) == []
