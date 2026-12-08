"""The switch and the facade: the routes keep calling a workspace, only three verbs change hands."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip('deepagents')
pytest.importorskip('langgraph')

pytestmark = pytest.mark.unit


class FakeRunner:
    def __init__(self):
        self.stopped = False
        self.turn_id = ''

    def stop(self):
        self.stopped = True


class FakeService:
    def __init__(self, conversation_id='conv_1'):
        self.conversation_id = conversation_id
        self.runner = FakeRunner()
        self.turns = []
        self.answers = []
        self.projects = []

    def _drives(self, turn):
        return str(getattr(self.runner, 'turn_id', '') or '') == str(turn.get('id') or '')

    def turn(self, text, attachments=None, pinned=None, tool_context=None, project=None):
        self.turns.append((text, attachments, pinned, tool_context))
        self.projects.append(project)
        return iter([{'type': 'text', 'text': 'ok'}])

    def answer(self, call_id, value):
        self.answers.append((call_id, value))
        return iter([{'type': 'done'}])


class Legacy:
    def __init__(self):
        self.store = SimpleNamespace(
            get_conversation=lambda conversation_id, account='': {'provider': 'ollama', 'model': 'm1'}
        )

    def providers(self):
        return [{'id': 'ollama'}]


def test_the_harness_is_the_default_and_still_delegates_reads(tmp_path, monkeypatch):
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.manager import WorkspaceManager

    monkeypatch.delenv('CIXI_FLAG_AGENT_HARNESS', raising=False)
    workspace = WorkspaceManager(str(tmp_path)).workspace('default')
    assert isinstance(workspace, HarnessWorkspace)
    assert workspace.providers()


def test_the_manager_always_returns_the_harness(tmp_path):
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.manager import WorkspaceManager

    workspace = WorkspaceManager(str(tmp_path)).workspace('default')
    assert isinstance(workspace, HarnessWorkspace)
    assert workspace.providers()


def test_ask_passes_the_request_and_its_attachments():
    from ai_host.harness.workspace import HarnessWorkspace

    captured = {}
    service = FakeService()

    def factory(*, account, **kwargs):
        captured.update({'account': account, **kwargs})
        return service

    facade = HarnessWorkspace(Legacy(), 'a1', service_factory=factory, store=Legacy().store)
    request = SimpleNamespace(
        text='你好',
        conversation_id='',
        provider='ollama',
        model='qwen3.5:4b',
        api_key='k',
        context_payload={'attachments': [{'type': 'text', 'text': '附件'}]},
    )
    events = list(facade.ask(request))

    assert events == [{'type': 'text', 'text': 'ok'}]
    assert captured == {
        'account': 'a1',
        'conversation_id': '',
        'provider_id': 'ollama',
        'model': 'qwen3.5:4b',
        'api_key': 'k',
        'thinking': False,
        'agent_mode': 'build',
    }
    assert service.turns == [
        (
            '你好',
            [{'type': 'text', 'text': '附件'}],
            [],
            {'account': 'a1', 'provider': 'ollama', 'model': 'qwen3.5:4b', 'api_key': 'k'},
        )
    ]


def test_the_composer_switches_reach_the_service():
    """thinking goes to the provider build; web_search steers THIS turn at the two web tools."""
    from ai_host.harness.workspace import WEB_SEARCH_DIRECTIVE, HarnessWorkspace

    captured = {}
    service = FakeService()

    def factory(*, account, **kwargs):
        captured.update({'account': account, **kwargs})
        return service

    facade = HarnessWorkspace(Legacy(), 'a1', service_factory=factory, store=Legacy().store)
    request = SimpleNamespace(
        text='查一下最新的公开规则',
        conversation_id='',
        provider='ollama',
        model='qwen3.5:4b',
        api_key='k',
        context_payload={},
        thinking=True,
        web_search=True,
        agent_mode='build',
    )
    list(facade.ask(request))

    assert captured['thinking'] is True
    text = service.turns[0][0]
    assert text.startswith(WEB_SEARCH_DIRECTIVE)
    assert text.endswith('查一下最新的公开规则')


def test_a_plan_mode_request_reaches_the_service():
    """The mode is a conversation setting; plan is honoured by the runner, not refused at the door."""
    from ai_host.harness.workspace import HarnessWorkspace

    calls = []

    def factory(*, account, **kwargs):
        calls.append(kwargs)
        return FakeService()

    facade = HarnessWorkspace(Legacy(), 'a1', service_factory=factory, store=Legacy().store)
    request = SimpleNamespace(
        text='写一个工作流',
        conversation_id='',
        provider='ollama',
        model='qwen3.5:4b',
        api_key='k',
        context_payload={},
        agent_mode='plan',
    )
    list(facade.ask(request))
    assert calls and calls[0]['agent_mode'] == 'plan'


def test_a_cooling_provider_refuses_before_a_new_turn_is_built():
    """The circuit spans turns: the same outage must not be rediscovered once per message."""
    from ai.providers import circuit
    from ai_host.harness.errors import HarnessError
    from ai_host.harness.workspace import HarnessWorkspace

    circuit.reset_for_tests()
    key = circuit.scope('a1', 'ollama')
    for _ in range(circuit.THRESHOLD):
        circuit.record_failure(key, 'ai.rateLimit')
    built = []
    facade = HarnessWorkspace(
        Legacy(), 'a1', service_factory=lambda **kwargs: built.append(kwargs) or FakeService(), store=Legacy().store
    )
    request = SimpleNamespace(
        text='你好',
        conversation_id='',
        provider='ollama',
        model='qwen3.5:4b',
        api_key='k',
        context_payload={},
    )
    try:
        with pytest.raises(HarnessError) as refused:
            facade.ask(request)
    finally:
        circuit.reset_for_tests()

    assert refused.value.key == 'ai.providerCoolingDown'
    assert refused.value.status == 429
    assert built == [], 'a cooling provider must not pay for building a service'


def test_a_turn_carries_the_open_projects_tag(tmp_path, monkeypatch):
    """The conversation a turn opens (or continues) belongs to the project that is open then."""
    from ai_host.harness.workspace import HarnessWorkspace
    from core.config import Config

    from services.projects.store import Project, bind, unbind

    monkeypatch.setattr(Config, 'DATA_DIR', str(tmp_path / 'data'))
    project = Project(tmp_path / 'paper')
    project.init('paper')
    service = FakeService()

    def factory(*, account, **kwargs):
        return service

    facade = HarnessWorkspace(Legacy(), 'a1', service_factory=factory, store=Legacy().store)
    request = SimpleNamespace(
        text='你好',
        conversation_id='',
        provider='ollama',
        model='qwen3.5:4b',
        api_key='k',
        context_payload={},
    )
    bind(project.root)
    try:
        list(facade.ask(request))
    finally:
        unbind()
    assert service.projects == [str(project.root)]


def test_references_are_expanded_and_tool_context_carries_the_composer_choice():
    from ai_host.harness.workspace import HarnessWorkspace

    class Host(Legacy):
        @staticmethod
        def resolve_reference(kind, identifier):
            return '' if identifier == 'missing' else f'{kind}:{identifier} 的内容'

    service = FakeService()
    facade = HarnessWorkspace(Host(), 'a1', service_factory=lambda **kwargs: service, store=Host().store)
    request = SimpleNamespace(
        text='总结',
        conversation_id='',
        provider='ollama',
        model='m1',
        api_key='k',
        skills=[],
        context_payload={
            'references': [{'kind': 'dataset', 'id': 'd1'}, {'kind': 'run', 'id': 'missing'}],
            'dataset_id': 'd1',
            'run_id': 'r1',
        },
    )
    list(facade.ask(request))

    text, _attachments, _pinned, context = service.turns[0]
    assert 'dataset:d1 的内容' in text
    assert 'run:missing 已不可读' in text
    assert text.endswith('总结')
    assert context == {
        'account': 'a1',
        'provider': 'ollama',
        'model': 'm1',
        'api_key': 'k',
        'dataset_id': 'd1',
        'run_id': 'r1',
    }


def test_a_resume_asks_the_stored_provider_for_its_key_before_the_stream_starts(monkeypatch):
    """A card's answer is a new provider call whose provider comes from the conversation row.

    The panel's own check names the *selected* provider, so it never covered a resume: the answer
    body used to travel without the key and the provider answered 401 under the started stream —
    right after a card the user had just answered, while the same key worked on the next message.
    """
    from ai_host.harness.errors import HarnessError
    from ai_host.harness.workspace import HarnessWorkspace

    store = SimpleNamespace(
        get_conversation=lambda conversation_id, account='': {'provider': 'openrouter', 'model': 'm'},
        last_message=lambda conversation_id, role: {'turn_id': 't1'},
        get_turn=lambda turn_id, account='': {'provider': 'openrouter', 'model': 'm'},
    )
    built = []

    def factory(**kwargs):
        built.append(kwargs)
        return FakeService()

    facade = HarnessWorkspace(StrictLegacy(), 'a1', service_factory=factory, store=store)
    asked = []

    def needs_key(provider_id):
        asked.append(provider_id)
        return SimpleNamespace(spec=SimpleNamespace(requires_key=True))

    monkeypatch.setattr(facade, 'provider_or_none', needs_key)
    with pytest.raises(HarnessError) as refused:
        list(facade.answer('conv_1', 'q1', {'q1': 'x'}))
    assert refused.value.key == 'ai.keyMissing'
    with pytest.raises(HarnessError) as refused:
        list(facade.retry('conv_1', 'a1'))
    assert refused.value.key == 'ai.keyMissing'
    assert asked == ['openrouter', 'openrouter'], 'the row names the provider the question is asked of'
    assert built == [], 'a keyless turn never builds a service'

    # The panel now sends the key with the card's answer, and that same card proceeds.
    list(facade.answer('conv_1', 'q1', {'q1': 'x'}, api_key='k'))
    assert built and built[-1]['api_key'] == 'k'

    # A provider that needs no key is never refused for lacking one.
    monkeypatch.setattr(
        facade, 'provider_or_none', lambda provider_id: SimpleNamespace(spec=SimpleNamespace(requires_key=False))
    )
    list(facade.answer('conv_1', 'q2', {'q2': 'y'}))


def test_the_runner_binds_and_resets_the_tool_context():
    from ai_host.harness.runner import HarnessRunner
    from ai_host.harness.tools import context

    seen = {}

    class Graph:
        def stream(self, payload, config, stream_mode):
            seen['inside'] = dict(context())
            yield 'updates', {}

    runner = HarnessRunner(Graph(), 'a1:c1', tool_context={'dataset_id': 'd1'})
    assert [event['type'] for event in runner.ask('x')] == ['done']
    assert seen['inside'] == {'dataset_id': 'd1'}
    assert context() == {}


def test_answer_maps_the_card_value_and_stop_reaches_the_runner():
    from ai_host.harness.workspace import HarnessWorkspace

    service = FakeService()
    facade = HarnessWorkspace(Legacy(), 'a1', service_factory=lambda **kwargs: service, store=Legacy().store)

    list(facade.answer('conv_1', 'q1', {'q1': 'ds1'}, api_key='k'))
    assert service.answers == [('q1', 'ds1')]

    list(facade.answer('conv_1', 'q2', {'approved': True}, api_key='k'))
    assert service.answers[-1] == ('q2', 'approve')

    assert facade.stop('conv_1') is True
    assert service.runner.stopped is True
    assert facade.stop('unknown') is False


class StrictLegacy:
    """Any delegation is a failure: these methods must be answered by the product's own store."""

    def __getattr__(self, name):
        raise AssertionError(f'delegated to the legacy facade: {name}')


def test_the_store_reads_never_touch_the_legacy_facade(tmp_path):
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    facade = HarnessWorkspace(StrictLegacy(), 'a1', store=store)

    conversation = facade.create_conversation('a1', '标题')
    assert [row['id'] for row in facade.conversations('a1')] == [conversation['id']]
    facade.store.append_message(conversation['id'], 't1', 'user', [{'type': 'text', 'text': '你好'}])
    assert [row['role'] for row in facade.messages(conversation['id'])] == ['user']
    facade.add_file('a1', 'a.txt', '/tmp/a.txt', 3)
    assert [row['name'] for row in facade.files('a1')] == ['a.txt']
    facade.add_memory('a1', '记住这件事')
    assert facade.artifacts('a1') == []


def test_subscribe_replays_from_the_cursor_and_ends(tmp_path):
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    facade = HarnessWorkspace(StrictLegacy(), 'a1', store=store)
    conversation = facade.create_conversation('a1', '重连')
    store.create_turn('t1', conversation['id'], 'a1')
    store.append_turn_event('t1', {'type': 'text', 'text': 'a'})
    store.append_turn_event('t1', {'type': 'text', 'text': 'b'})
    store.set_turn_state('t1', 'settled')

    assert [row['text'] for row in facade.subscribe('t1')] == ['a', 'b']
    assert [row['text'] for row in facade.subscribe('t1', after=1)] == ['b']


def test_subscribe_settles_a_turn_whose_runner_is_gone(tmp_path):
    """A turn left `streaming` by a dead process must not keep a reattach stream (and the panel's
    thread list) waiting forever: the reader settles it as interrupted, once, and the stream ends."""
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    facade = HarnessWorkspace(StrictLegacy(), 'a1', store=store)
    conversation = facade.create_conversation('a1', '没人驱动')
    store.create_turn('t9', conversation['id'], 'a1')
    store.append_turn_event('t9', {'type': 'text', 'text': 'a'})
    store.append_message(
        conversation['id'], 't9', 'assistant', [{'type': 'text', 'text': '写在半路'}], status='streaming'
    )
    store.set_turn_state('t9', 'streaming')

    assert [row['text'] for row in facade.subscribe('t9')] == ['a']
    assert store.get_turn('t9')['state'] == 'interrupted'
    assert [row['status'] for row in store.list_messages(conversation['id'])] == ['interrupted']


def test_a_live_runner_keeps_its_turn_open(tmp_path):
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('a1', '还在跑')
    store.create_turn('t8', conversation['id'], 'a1')
    store.set_turn_state('t8', 'streaming')

    service = FakeService(conversation['id'])
    service.runner.turn_id = 't8'
    from ai_host.harness.workspace import _track

    _track(conversation['id'], service)

    assert service._drives(store.get_turn('t8')) is True
    assert store.get_turn('t8')['state'] == 'streaming'


def test_boot_recovery_settles_turns_and_does_not_create_a_store(tmp_path, monkeypatch):
    from ai_host.harness import factory
    from ai_host.store import Store

    monkeypatch.setattr(factory, '_data_dir', lambda account: tmp_path)
    assert factory.settle_interrupted_turns('default') == 0
    assert not (tmp_path / 'ai_workspace' / 'ai.db').exists(), 'a boot sweep must not create ai.db'

    store = Store(str(tmp_path / 'ai_workspace' / 'ai.db'))
    conversation = store.create_conversation('default', '崩溃')
    store.create_turn('t7', conversation['id'], 'default')
    store.set_turn_state('t7', 'streaming')
    store.append_message(conversation['id'], 't7', 'assistant', [{'type': 'text', 'text': '半截'}], status='streaming')
    store.close()

    assert factory.settle_interrupted_turns('default') == 1
    reopened = Store(str(tmp_path / 'ai_workspace' / 'ai.db'))
    assert reopened.get_turn('t7')['state'] == 'interrupted'
    assert [row['status'] for row in reopened.list_messages(conversation['id'])] == ['interrupted']
    reopened.close()


def test_retry_reuses_the_last_turns_provider_and_text(tmp_path):
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('a1', '重跑')
    store.append_message(conversation['id'], 't1', 'user', [{'type': 'text', 'text': '重跑我'}])
    store.create_turn('t1', conversation['id'], 'a1', provider='deepseek', model='deepseek-chat')

    seen = {}

    class RetryService(FakeService):
        def retry_turn(self, text):
            seen['text'] = text
            return iter([{'type': 'done'}])

    facade = HarnessWorkspace(
        StrictLegacy(),
        'a1',
        service_factory=lambda **kwargs: seen.update(kwargs) or RetryService(),
        store=store,
    )
    list(facade.retry(conversation['id'], 'a1', 'k'))

    assert seen['provider_id'] == 'deepseek'
    assert seen['model'] == 'deepseek-chat'
    assert seen['text'] == '重跑我'


def test_steer_refuses_instead_of_queueing_a_command_nothing_reads(tmp_path):
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    facade = HarnessWorkspace(StrictLegacy(), 'a1', store=store)
    conversation = facade.create_conversation('a1', '插话')
    store.create_turn('t2', conversation['id'], 'a1')
    store.set_turn_state('t2', 'streaming')

    assert facade.steer(conversation['id'], '改一下') is False
    assert store.take_turn_commands('t2') == [], 'a refused steer must not leave a command behind'


def test_create_conversation_binds_a_folder_under_the_workspace_tree(tmp_path):
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    facade = HarnessWorkspace(StrictLegacy(), 'a1', store=store, workspace_base=tmp_path / 'workspaces')
    conversation = facade.create_conversation('a1', '文件夹')

    state = facade.workspace('a1', conversation['id']).describe()
    assert state['configured'] is True and state['exists'] is True
    # A chat's folder is named, not located: the browser is never handed the disk path.
    assert 'folder' not in state
    assert state['folder_name'] == conversation['id']
    assert state['workspace_kind'] == 'auto'
    assert facade.workspace('a1', conversation['id']).root().endswith(conversation['id'])
    assert facade.workspace('a1', conversation['id']).clear_root()['configured'] is False


def test_the_account_folder_still_answers_its_path(tmp_path):
    """The picker starts from the account default, which belongs to the person, not to one chat."""
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    facade = HarnessWorkspace(StrictLegacy(), 'a1', store=store, workspace_base=tmp_path / 'workspaces')
    facade.workspace('a1').set_root(str(tmp_path))

    state = facade.workspace('a1').describe()
    assert state['folder'] == str(tmp_path)
    assert state['folder_name'] == tmp_path.name


def test_a_folder_that_is_a_filesystem_root_still_has_a_name():
    from ai_host.harness.files import _folder_name

    for root in ('D:\\', 'C:/', '\\\\server\\share'):
        assert _folder_name(root), root
    assert _folder_name('') == ''


def test_steer_is_accepted_only_while_a_runner_is_live(tmp_path):
    from ai_host.harness.workspace import HarnessWorkspace, _track
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('a1', 'steer')
    service = FakeService()
    service.runner.turn_id = 't1'
    _track(conversation['id'], service)
    # A steer arrives in its own request, which asks the manager for a fresh facade.
    other_request = HarnessWorkspace(StrictLegacy(), 'a1', store=store)

    assert other_request.steer(conversation['id'], '改用 ds2') is True
    assert store.take_turn_commands('t1') == [('steer', {'text': '改用 ds2'})]
    assert other_request.steer('unknown', 'x') is False


def test_stop_reaches_the_runner_from_another_request(tmp_path):
    """停止 used to answer "nothing to stop" whenever it was not the request that started the turn."""
    from ai_host.harness.workspace import HarnessWorkspace, _track
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('a1', 'stop')
    service = FakeService()
    service.runner.turn_id = 't1'
    _track(conversation['id'], service)
    other_request = HarnessWorkspace(StrictLegacy(), 'a1', store=store)

    assert other_request.stop(conversation['id']) is True
    assert service.runner.stopped is True
    assert other_request.stop('unknown') is False


def test_another_account_cannot_stop_steer_or_forget_a_live_turn():
    """A conversation id is an addressing key, not an authorization.

    The live service registry is process-global; without the owner on the entry a second account
    that learned an id could stop/steer another account's turn even when the transcript itself is
    isolated in another database.
    """
    from ai_host.harness.workspace import HarnessWorkspace, _track

    service = FakeService('conv_b')
    service.runner.turn_id = 't1'
    _track('conv_b', service, 'b1')

    class SharedLookup:
        """Pretend the row is visible to the caller; only the registry owner must refuse it."""

        @staticmethod
        def get_conversation(conversation_id, account=''):
            return {'id': conversation_id}

    other = HarnessWorkspace(StrictLegacy(), 'a1', store=SharedLookup())
    assert other.stop('conv_b') is False
    assert other.steer('conv_b', '换一个方向') is False
    other.forget('conv_b')
    assert service.runner.stopped is False, 'neither stop nor steer reached the runner'

    owner = HarnessWorkspace(StrictLegacy(), 'b1', store=SharedLookup())
    assert owner.stop('conv_b') is True
    assert service.runner.stopped is True
