"""The four product reads the panel uses every session: settings, skills, providers, models."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from ai_host.harness.workspace import HarnessWorkspace
from ai_host.store import Store

pytestmark = pytest.mark.unit


class Legacy:
    def __getattr__(self, name):
        raise AssertionError(f'delegated to the legacy facade: {name}')


class BootstrapHost(Legacy):
    """Bootstrap's one host fact: the runtime capabilities the panel shows."""

    def environment(self):
        return SimpleNamespace(capabilities=lambda: {})


@pytest.fixture
def facade(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    return HarnessWorkspace(Legacy(), 'a1', store=store, workspace_base=tmp_path / 'workspaces'), store


@pytest.fixture
def boot_facade(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    return HarnessWorkspace(BootstrapHost(), 'a1', store=store, workspace_base=tmp_path / 'workspaces')


def test_settings_come_from_the_product_schema_and_write_back(facade):
    space, _store = facade
    schema = {row['key']: row for row in space.settings_schema()}
    assert 'page_load_timeout' in schema
    assert schema['page_load_timeout']['kind'] == 'int'

    original = space.settings.all().get('page_load_timeout')
    try:
        assert space.set_setting('page_load_timeout', 45)['value'] == 45
        assert space.settings.all()['page_load_timeout'] == 45
    finally:
        space.set_setting('page_load_timeout', original)


def test_skills_join_builtins_plugins_and_the_accounts_own(facade):
    space, _store = facade
    ids = {row['id'] for row in space.skills.list('a1')}
    assert 'workflow' in ids

    space.save_skill('a1', {'id': 'my_skill', 'name': '我的技能', 'prompt': '做事'})
    assert 'my_skill' in {row['id'] for row in space.skills.list('a1')}

    forked = space.fork_skill('a1', 'my_skill')
    assert forked['id'] == 'my_skill_copy'
    assert space.delete_skill('a1', 'my_skill') is True


def test_a_user_skill_may_not_shadow_a_builtin(facade):
    space, _store = facade
    with pytest.raises(Exception) as refused:
        space.save_skill('a1', {'id': 'workflow', 'prompt': 'x'})
    assert 'skill.builtinConflict' in str(refused.value)


def test_providers_and_models_are_the_product_catalog(facade, monkeypatch):
    space, _store = facade
    assert any(row['id'] == 'ollama' for row in space.providers())

    from ai.providers import registry

    monkeypatch.setattr(registry, 'list_models', lambda provider_id, api_key='', host='': [{'id': 'm1'}])
    assert space.models('ollama') == [{'id': 'm1'}]


def test_bootstrap_adopts_the_live_catalogue_of_a_public_models_provider(boot_facade, monkeypatch):
    """The picker is painted from bootstrap, so the gateway's own list must replace the fallback."""
    from ai.providers import registry

    space = boot_facade
    provider = registry.PROVIDERS['opencode_go']
    declared = provider.spec
    live = [
        {'id': 'glm-5.4', 'label': 'GLM-5.4', 'max_context': 1_000_000, 'capabilities': ['tools', 'thinking']},
        {'id': 'fresh-free', 'label': 'Fresh Free', 'max_context': 262_144, 'capabilities': ['tools']},
    ]
    # Every provider that publishes its catalogue is read; pin the other one so this measures Go.
    others = [item for item in registry.PROVIDERS.values() if item.spec.public_models and item is not provider]
    for item in others:
        monkeypatch.setattr(item, 'list_models', lambda api_key='', host='', timeout=0: [])
    monkeypatch.setattr(provider, 'list_models', lambda api_key='', host='', timeout=0: live)
    try:
        answer = space.bootstrap('a1')
        row = next(item for item in answer['providers'] if item['id'] == 'opencode_go')
        assert [model['id'] for model in row['models']] == ['glm-5.4', 'fresh-free']
        assert provider.spec.model('fresh-free').max_context == 262_144
    finally:
        provider.spec = declared


def test_a_catalogue_that_cannot_be_read_keeps_the_declared_list(boot_facade, monkeypatch):
    from ai.providers import registry

    space = boot_facade
    provider = registry.PROVIDERS['opencode_go']
    declared = provider.spec

    def offline(**_kwargs):
        raise OSError('offline')

    for item in registry.PROVIDERS.values():
        if item.spec.public_models:
            monkeypatch.setattr(item, 'list_models', offline)
    answer = space.bootstrap('a1')

    row = next(item for item in answer['providers'] if item['id'] == 'opencode_go')
    assert any(model['id'] == 'deepseek-v4.1-flash' for model in row['models']), 'the fallback paints'
    assert provider.spec is declared, 'a failed read must not touch the declared catalogue'


def test_traces_and_the_tree_come_from_the_store(facade):
    space, store = facade
    conversation = store.create_conversation('a1', '追踪')
    store.create_turn('t1', conversation['id'], 'a1')
    root = store.add_trace('t1', conversation['id'], 'a1', kind='llm', name='provider')
    store.add_trace('t1', conversation['id'], 'a1', kind='tool', name='dataset_query', parent=root['trace_id'])

    assert [span['name'] for span in space.traces('t1', 'a1')] == ['provider', 'dataset_query']
    tree = space.trace_tree('t1', 'a1')
    assert [node['name'] for node in tree['roots']] == ['provider']
    assert [child['name'] for child in tree['roots'][0]['children']] == ['dataset_query']


def test_apply_artifact_marks_the_row_and_calls_the_host(tmp_path):

    class HostLegacy(Legacy):
        @staticmethod
        def apply_artifact(kind, payload):
            return {'applied': kind}

    store = Store(str(tmp_path / 'ai.db'))
    space = HarnessWorkspace(HostLegacy(), 'a1', store=store)
    conversation = store.create_conversation('a1', '产物')
    row = store.save_artifact('a1', conversation['id'], 'markdown', {'text': 'x'})

    result = space.apply_artifact('a1', row['id'])
    assert result['result'] == {'applied': 'markdown'}
    assert store.get_artifact(row['id'])['status'] == 'applied'


def test_slash_commands_are_explicit(facade):
    space, _store = facade
    assert space.command('/skills')['result']['skills']
    with pytest.raises(Exception) as refused:
        space.command('/unknown')
    assert 'command.unknown' in str(refused.value)


def test_history_problems_name_the_shapes_a_model_cannot_carry(monkeypatch):
    from ai_host.harness.catalog_view import CatalogView

    class Spec:
        models = ()
        models_url = ''

        def model(self, model):
            return None

        def supports(self, capability, model=''):
            return capability == 'vision'

    class Provider:
        spec = Spec()

    from ai.providers import registry

    monkeypatch.setattr(registry, 'get_provider', lambda provider_id: Provider())
    problems = CatalogView().history_problems('fake', 'm', [{'blocks': [{'type': 'tool_use'}, {'type': 'image'}]}])
    assert problems == ['tools', 'inline_images']
