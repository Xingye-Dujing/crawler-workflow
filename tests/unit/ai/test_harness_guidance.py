"""Mid-turn guidance: queued once, injected before the next model call, drained."""

from __future__ import annotations

import threading

import pytest
from ai_host.harness.guidance import GuidanceMiddleware, bind, reset
from ai_host.store import Store

pytestmark = pytest.mark.unit


class Request:
    def __init__(self, messages):
        self.messages = list(messages)

    def override(self, **kwargs):
        return Request(kwargs.get('messages', self.messages))


def test_guidance_is_injected_and_consumed_once(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('a1', '指导')
    store.create_turn('t1', conversation['id'], 'a1')
    store.add_turn_command('t1', 'steer', {'text': '改用 ds2'})

    seen = {}

    def handler(request):
        seen['messages'] = request.messages
        return 'ok'

    token = bind(store, 't1')
    try:
        GuidanceMiddleware().wrap_model_call(Request(['first']), handler)
    finally:
        reset(token)

    contents = [str(getattr(message, 'content', message)) for message in seen['messages']]
    assert any('改用 ds2' in content for content in contents)
    assert store.take_turn_commands('t1') == [], 'a command is consumed once'


def test_no_command_means_no_injected_message(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    seen = {}

    def handler(request):
        seen['messages'] = request.messages
        return 'ok'

    token = bind(store, 't1')
    try:
        GuidanceMiddleware().wrap_model_call(Request(['first']), handler)
    finally:
        reset(token)

    assert seen['messages'] == ['first']


def test_a_steer_queued_mid_turn_reaches_the_next_model_call(tmp_path):
    import sqlite3

    from ai.types import ToolSpec
    from ai_host.harness.graph import build
    from ai_host.harness.service import HarnessService
    from ai_host.harness.tools import build_all
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from langgraph.checkpoint.sqlite import SqliteSaver

    calls = []
    gate = threading.Event()

    class RecordingChat(BaseChatModel):
        index: int = 0

        @property
        def _llm_type(self):
            return 'recording'

        def _generate(self, messages, stop=None, run_manager=None, **kwargs):
            calls.append(list(messages))
            self.index += 1
            if self.index == 1:
                reply = AIMessage(content='', tool_calls=[{'name': 'demo_note', 'args': {'x': '1'}, 'id': 'c1'}])
            else:
                reply = AIMessage(content='完成')
            return ChatResult(generations=[ChatGeneration(message=reply)])

        def bind_tools(self, tools, **kwargs):
            return self

    def handler(args, ctx):
        gate.wait(5)
        return {'ok': True}

    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('a1', '中途指导')
    graph = build(
        model=RecordingChat(),
        tools=build_all(
            {
                'demo_note': ToolSpec(
                    'demo_note', '写一条', {'type': 'object', 'properties': {'x': {'type': 'string'}}}, handler=handler
                )
            }
        ),
        system_prompt='x',
        workspace_dir=tmp_path,
        checkpointer=SqliteSaver(sqlite3.connect(tmp_path / 'cp.sqlite', check_same_thread=False)),
        interrupt_on={},
        use_skills=False,
        middleware=[GuidanceMiddleware()],
    )
    service = HarnessService(store, graph, account='a1', conversation_id=conversation['id'])

    steered = False
    for event in service.turn('开始'):
        if event['type'] == 'tool_start' and not steered:
            # The turn is driven on its own thread; hold the tool until the guidance is queued, so
            # the next model call is the one that must carry it.
            turn = store.active_turn(conversation['id'], 'a1')
            store.add_turn_command(str(turn['id']), 'steer', {'text': '改用 ds2'})
            gate.set()
            steered = True

    assert steered is True
    assert any('改用 ds2' in str(getattr(message, 'content', '')) for message in calls[1]), (
        'the second model call must carry the guidance'
    )
