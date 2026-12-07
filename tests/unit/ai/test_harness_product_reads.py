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
    return HarnessWorkspace(Legacy(), 'u_0123456789ab', store=store, workspace_base=tmp_path / 'workspaces'), store


@pytest.fixture
def boot_facade(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    return HarnessWorkspace(BootstrapHost(), 'u_0123456789ab', store=store, workspace_base=tmp_path / 'workspaces')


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
    ids = {row['id'] for row in space.skills.list('u_0123456789ab')}
    assert 'workflow' in ids

    space.save_skill('u_0123456789ab', {'id': 'my_skill', 'name': '我的技能', 'prompt': '做事'})
    assert 'my_skill' in {row['id'] for row in space.skills.list('u_0123456789ab')}

    forked = space.fork_skill('u_0123456789ab', 'my_skill')
    assert forked['id'] == 'my_skill_copy'
    assert space.delete_skill('u_0123456789ab', 'my_skill') is True


def test_a_user_skill_may_not_shadow_a_builtin(facade):
    space, _store = facade
    with pytest.raises(Exception) as refused:
        space.save_skill('u_0123456789ab', {'id': 'workflow', 'prompt': 'x'})
    assert getattr(refused.value, 'key', '') == 'skill.builtinConflict'
    assert str(refused.value) != 'skill.builtinConflict', 'the exception carries a sentence, not its key'


def test_providers_and_models_are_the_product_catalog(facade, monkeypatch):
    space, _store = facade
    assert any(row['id'] == 'ollama' for row in space.providers())

    from ai.providers import registry

    monkeypatch.setattr(registry, 'list_models', lambda provider_id, api_key='', host='': [{'id': 'm1'}])
    assert space.models('ollama') == [{'id': 'm1'}]


def test_bootstrap_paints_without_waiting_on_a_gateway_catalogue(boot_facade, monkeypatch):
    """Two HTTP calls on the bootstrap path delayed the panel's first paint by seconds; the panel
    asks for the selected provider's list after it has drawn, and that read adopts the rows."""
    from ai.providers import registry

    space = boot_facade
    provider = registry.PROVIDERS['opencode_go']
    declared = provider.spec
    live = [
        {'id': 'glm-5.4', 'label': 'GLM-5.4', 'max_context': 1_000_000, 'capabilities': ['tools', 'thinking']},
        {'id': 'fresh-free', 'label': 'Fresh Free', 'max_context': 262_144, 'capabilities': ['tools']},
    ]
    calls: list[str] = []
    monkeypatch.setattr(provider, 'list_models', lambda api_key='', host='', timeout=0: calls.append('go') or live)
    try:
        answer = space.bootstrap('u_0123456789ab')
        assert calls == [], 'bootstrap must not call the gateway'
        row = next(item for item in answer['providers'] if item['id'] == 'opencode_go')
        assert 'fresh-free' not in [model['id'] for model in row['models']], 'the declared fallback paints'

        models = space.models('opencode_go')
        assert [model['id'] for model in models] == ['glm-5.4', 'fresh-free']
        assert provider.spec.model('fresh-free').max_context == 262_144
    finally:
        provider.spec = declared


def test_an_off_panel_withdraws_its_tools_and_skills_from_the_panel(boot_facade):
    """The panel lists what the turn will actually offer: a switched-off panel's tool and skill
    are not shown, and a stale picker cannot pin that skill either."""
    from panel_host import layout

    space = boot_facade
    account = 'u_0123456789ab'
    before = space.bootstrap(account)
    assert 'todo_list' in {row['name'] for row in before['tools']}
    assert 'todo_keeper' in {row['id'] for row in space.skills.list(account)}

    layout.update(account, {'hidden': ['todos', 'knowledge']})
    try:
        after = space.bootstrap(account)
        assert 'todo_list' not in {row['name'] for row in after['tools']}
        offered = {row['id'] for row in space.skills.list(account)}
        assert 'todo_keeper' not in offered and 'knowledge_curator' not in offered
        with pytest.raises(Exception) as refused:
            space._pinned_skills(['todo_keeper'])
        assert refused.value.key == 'skill.unknown'
    finally:
        layout.path(account).unlink(missing_ok=True)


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
    space.bootstrap('u_0123456789ab')

    models = space.models('opencode_go')
    assert any(model['id'] == 'deepseek-v4.1-flash' for model in models), 'the declared list answers'
    assert provider.spec is declared, 'a failed read must not touch the declared catalogue'


def test_traces_and_the_tree_come_from_the_store(facade):
    space, store = facade
    conversation = store.create_conversation('u_0123456789ab', '追踪')
    store.create_turn('t1', conversation['id'], 'u_0123456789ab')
    root = store.add_trace('t1', conversation['id'], 'u_0123456789ab', kind='llm', name='provider')
    store.add_trace(
        't1', conversation['id'], 'u_0123456789ab', kind='tool', name='dataset_query', parent=root['trace_id']
    )

    assert [span['name'] for span in space.traces('t1', 'u_0123456789ab')] == ['provider', 'dataset_query']
    tree = space.trace_tree('t1', 'u_0123456789ab')
    assert [node['name'] for node in tree['roots']] == ['provider']
    assert [child['name'] for child in tree['roots'][0]['children']] == ['dataset_query']


def test_apply_artifact_marks_the_row_and_calls_the_host(tmp_path):

    class HostLegacy(Legacy):
        @staticmethod
        def apply_artifact(kind, payload):
            return {'applied': kind}

    store = Store(str(tmp_path / 'ai.db'))
    space = HarnessWorkspace(HostLegacy(), 'u_0123456789ab', store=store)
    conversation = store.create_conversation('u_0123456789ab', '产物')
    row = store.save_artifact('u_0123456789ab', conversation['id'], 'markdown', {'text': 'x'})

    result = space.apply_artifact('u_0123456789ab', row['id'])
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
