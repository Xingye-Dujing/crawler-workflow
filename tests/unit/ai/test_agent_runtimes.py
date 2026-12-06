"""The runtime catalogue, the pre-turn scope and the prompt mapping 鈥?the rules with no process.

A runtime is listed even when it cannot run (the reason is the product's answer), a scope is decided
before the turn because a permission pause cannot be resumed, and an attachment reaches the CLI as
the block it can read.
"""

import pytest
from ai import agents
from ai.agents import prompt as prompt_blocks
from ai.agents import registry, turn
from ai.agents.spec import SCOPES
from ai.errors import AIError

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def fresh_probe():
    registry.forget()
    yield
    registry.forget()


def test_the_catalogue_lists_both_runtimes_in_a_stable_order():
    assert registry.ORDER == ('opencode', 'codebuddy')
    assert set(registry.RUNTIMES) == {'opencode', 'codebuddy'}
    assert SCOPES == ('read', 'project', 'full')


def test_an_unknown_runtime_is_refused_by_name():
    with pytest.raises(AIError) as raised:
        registry.get('nope')
    assert raised.value.key == 'ai.runtimeUnknown'


def test_an_installed_runtime_is_available_and_carries_its_version(monkeypatch):
    monkeypatch.setattr(registry, 'resolve', lambda spec: '/usr/bin/' + spec.command)
    monkeypatch.setattr(registry, '_version', lambda path: '9.9.9')
    row = registry.catalog()[0]
    assert row['id'] == 'opencode' and row['available'] is True
    assert row['version'] == '9.9.9' and row['why_not_key'] == ''


def test_a_missing_runtime_names_the_program_and_the_override(monkeypatch):
    monkeypatch.setattr(registry, 'resolve', lambda spec: '')
    row = registry.catalog()[0]
    assert row['available'] is False
    assert row['why_not_key'] == 'ai.runtimeMissing'
    assert row['why_not_text']


def test_cloud_mode_refuses_a_local_runtime_by_name(monkeypatch):
    from core.config import Config

    monkeypatch.setattr(registry, 'resolve', lambda spec: '/usr/bin/x')
    monkeypatch.setattr(Config, 'CLOUD_MODE', True)
    rows = {row['id']: row for row in registry.catalog()}
    assert rows['opencode']['local_available'] is False
    assert rows['opencode']['why_not_key'] == 'ai.runtimeCloud'


def test_the_command_line_carries_the_scope_flags_the_cli_declares(monkeypatch):
    monkeypatch.setattr(registry, 'resolve', lambda spec: '/usr/bin/' + spec.command)
    args = registry.argv(registry.RUNTIMES['codebuddy'], 'project')
    assert args[:3] == ['/usr/bin/codebuddy', '--acp', '--permission-mode']


def test_a_read_scope_permits_reading_but_not_writing():
    assert turn.allowed('read', {'kind': 'read'}, 'C:/p') is True
    assert turn.allowed('read', {'kind': 'edit', 'locations': [{'path': 'C:/p/a.txt'}]}, 'C:/p') is False
    assert turn.allowed('read', {'kind': 'execute'}, 'C:/p') is False


def test_a_project_scope_permits_an_edit_only_inside_the_project(tmp_path):
    root = str(tmp_path)
    inside = {'kind': 'edit', 'locations': [{'path': str(tmp_path / 'a.txt')}]}
    outside = {'kind': 'edit', 'locations': [{'path': str(tmp_path.parent / 'b.txt')}]}
    assert turn.allowed('project', inside, root) is True
    assert turn.allowed('project', outside, root) is False
    assert turn.allowed('project', {'kind': 'edit', 'locations': []}, root) is False


def test_a_full_scope_permits_every_kind():
    for kind in ('read', 'edit', 'delete', 'execute', 'fetch', 'switch_mode'):
        assert turn.allowed('full', {'kind': kind}, 'C:/p') is True


def test_an_allow_answer_prefers_the_once_option():
    options = [
        {'optionId': 'always', 'kind': 'allow_always'},
        {'optionId': 'once', 'kind': 'allow_once'},
        {'optionId': 'no', 'kind': 'reject_once'},
    ]
    assert turn.pick_option(options, True) == 'once'
    assert turn.pick_option(options, False) == 'no'


def test_a_request_with_one_option_is_answered_rather_than_left_hanging():
    assert turn.pick_option([{'optionId': 'only', 'kind': 'allow_always'}], False) == 'only'


def test_the_permission_handler_answers_the_owner_scope(tmp_path):
    handler = turn.permission_handler('read', str(tmp_path))
    answer = handler(
        'session/request_permission',
        {
            'toolCall': {'kind': 'edit', 'locations': [{'path': str(tmp_path / 'a.txt')}]},
            'options': [
                {'optionId': 'allow_once', 'kind': 'allow_once'},
                {'optionId': 'reject_once', 'kind': 'reject_once'},
            ],
        },
    )
    assert answer == {'outcome': {'outcome': 'selected', 'optionId': 'reject_once'}}


def test_a_prompt_keeps_text_and_turns_a_data_url_into_an_image_block():
    blocks = prompt_blocks.blocks(
        [
            {'type': 'text', 'text': 'look'},
            {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,AAAA'}},
            {'name': 'notes.md', 'text': 'hello'},
        ]
    )
    assert blocks[0] == {'type': 'text', 'text': 'look'}
    assert blocks[1] == {'type': 'image', 'data': 'AAAA', 'mimeType': 'image/png'}
    assert blocks[2]['text'].endswith('hello') and 'notes.md' in blocks[2]['text']


def test_an_empty_prompt_is_empty_not_a_guess():
    assert prompt_blocks.blocks('') == []
    assert prompt_blocks.blocks([]) == []


def test_a_model_list_is_cached_and_a_fresh_probe_skips_the_cache(monkeypatch, tmp_path):
    from ai.agents import turn as turn_module

    turn_module._MODELS_CACHE.clear()
    probes = []
    monkeypatch.setattr(
        turn_module,
        '_probe_models',
        lambda **kwargs: probes.append(kwargs) or {'models': [{'id': 'm1', 'label': 'M1'}], 'current': 'm1'},
    )
    spec = registry.RUNTIMES['opencode']
    first = turn_module.models(spec=spec, cwd=str(tmp_path))
    second = turn_module.models(spec=spec, cwd=str(tmp_path))
    third = turn_module.models(spec=spec, cwd=str(tmp_path), fresh=True)
    turn_module._MODELS_CACHE.clear()
    assert first == second == third
    assert len(probes) == 2  # the cached read asked nothing; the fresh one asked again


def test_the_factory_builds_a_one_node_service_for_a_runtime(monkeypatch, tmp_path):
    from ai_host.harness import factory

    monkeypatch.setattr(agents.registry, 'resolve', lambda spec: '/usr/bin/' + spec.command)
    monkeypatch.setattr(factory, 'runtime_root', lambda account: str(tmp_path))
    service = factory.service(account='default', runtime='opencode', scope='read')
    assert service.provider == 'opencode'
    assert service.cancel_event is not None
    assert type(service.graph).__name__ == 'CompiledStateGraph'


def test_the_factory_refuses_an_unknown_runtime_and_a_cloud_host(monkeypatch):
    from ai_host.harness import factory
    from ai_host.harness.errors import HarnessError

    with pytest.raises(HarnessError) as raised:
        factory.service(account='default', runtime='nope')
    assert raised.value.key == 'ai.runtimeUnknown'

    from core.config import Config

    monkeypatch.setattr(Config, 'CLOUD_MODE', True)
    with pytest.raises(HarnessError) as cloud:
        factory.service(account='default', runtime='opencode')
    assert cloud.value.key == 'ai.runtimeCloud'
