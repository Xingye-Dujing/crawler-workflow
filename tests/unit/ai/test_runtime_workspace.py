"""The facade's external-agent paths: the runtime reaches the service, and the conversation keeps it.

The HTTP layer is thin, so this is where "a runtime turn never looks up a provider" is proved: no key
check, no cooling check, no pinned product skill, and the conversation's own columns record the brain
it was last sent with.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from ai_host.store import Store

pytestmark = pytest.mark.unit


class FakeService:
    def __init__(self, conversation_id: str = 'conv_1'):
        self.conversation_id = conversation_id
        self.runner = None
        self.turns = []

    def turn(self, text, attachments=None, pinned=None, tool_context=None, project=None):
        self.turns.append({'text': text, 'pinned': pinned})
        return iter([{'type': 'done'}])

    def retry_turn(self, text):
        self.turns.append({'text': text, 'pinned': []})
        return iter([{'type': 'done'}])

    def branch(self, message_id):
        return {'message_id': message_id}


class Host:
    def bind_account(self, *_args):
        return None

    def resolve_reference(self, _kind, _identifier):
        return ''


def _request(**overrides):
    base = dict(
        text='hi',
        conversation_id='conv_1',
        provider='',
        model='',
        api_key='',
        context_payload={},
        skills=['some-skill'],
        thinking=False,
        web_search=True,
        agent_mode='build',
        runtime='opencode',
        scope='project',
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _workspace(tmp_path, built):
    from ai_host.harness.workspace import HarnessWorkspace

    store = Store(str(tmp_path / 'ai.db'))
    store.create_conversation('a1', conversation_id='conv_1')
    facade = HarnessWorkspace(
        Host(),
        'a1',
        service_factory=lambda **kwargs: built.append(kwargs) or FakeService(),
        store=store,
    )
    return facade, store


def test_a_runtime_turn_never_asks_for_a_provider_key_and_pins_no_product_skill(tmp_path):
    built = []
    facade, store = _workspace(tmp_path, built)
    try:
        list(facade.ask(_request(api_key='')))
        options = built[0]
        assert options['runtime'] == 'opencode' and options['scope'] == 'project'
        assert options['provider_id'] == ''
        assert store.get_conversation('conv_1', 'a1')['runtime'] == 'opencode'
        assert store.get_conversation('conv_1', 'a1')['scope'] == 'project'
    finally:
        store.close()


def test_the_turn_pins_no_skill_for_a_runtime(tmp_path):
    class Recorder(FakeService):
        def __init__(self):
            super().__init__()
            self.pinned = None

        def turn(self, text, attachments=None, pinned=None, tool_context=None, project=None):
            self.pinned = pinned
            return super().turn(text, attachments, pinned, tool_context, project)

    from ai_host.harness.workspace import HarnessWorkspace

    store = Store(str(tmp_path / 'ai.db'))
    store.create_conversation('a1', conversation_id='conv_1')
    service = Recorder()
    facade = HarnessWorkspace(Host(), 'a1', service_factory=lambda **kwargs: service, store=store)
    try:
        list(facade.ask(_request()))
        assert service.pinned == []
    finally:
        store.close()


def test_a_retry_of_a_runtime_turn_stays_on_the_runtime(tmp_path):
    built = []
    facade, store = _workspace(tmp_path, built)
    try:
        store.create_turn('turn_1', 'conv_1', 'a1', provider='opencode', model='')
        store.append_message('conv_1', 'turn_1', 'user', [{'type': 'text', 'text': 'earlier'}])
        store.set_conversation_runtime('conv_1', 'a1', 'opencode', 'full')
        events = list(facade.retry('conv_1', 'a1'))
        assert events == [{'type': 'done'}]
        assert built[0]['runtime'] == 'opencode' and built[0]['scope'] == 'full'
        assert built[0]['provider_id'] == ''
    finally:
        store.close()


def test_a_branch_of_a_runtime_conversation_builds_the_runtime_service(tmp_path):
    built = []
    facade, store = _workspace(tmp_path, built)
    try:
        store.patch_conversation('conv_1', 'a1', provider='opencode', model='')
        store.set_conversation_runtime('conv_1', 'a1', 'opencode', 'read')
        facade.branch('conv_1', 'msg_1', 'a1')
        assert built[0]['runtime'] == 'opencode' and built[0]['scope'] == 'read'
    finally:
        store.close()
