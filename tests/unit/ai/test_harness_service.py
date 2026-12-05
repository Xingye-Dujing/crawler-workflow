"""The service that turns one message into a persisted turn, and one answer into its continuation."""

from __future__ import annotations

import sqlite3

import pytest

pytest.importorskip('deepagents')
pytest.importorskip('langgraph')

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.sqlite import SqliteSaver

pytestmark = pytest.mark.unit


class ScriptedChat(BaseChatModel):
    replies: list
    index: int = 0

    @property
    def _llm_type(self) -> str:
        return 'scripted'

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        reply = self.replies[min(self.index, len(self.replies) - 1)]
        self.index += 1
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def bind_tools(self, tools, **kwargs):
        return self


def _stack(tmp_path, replies, tools, index=0):
    from ai_host.harness.graph import build
    from ai_host.harness.service import HarnessService
    from ai_host.manager import WorkspaceManager

    store = WorkspaceManager(str(tmp_path)).workspace('default').store
    graph = build(
        model=ScriptedChat(replies=replies, index=index),
        tools=tools,
        system_prompt='You are a test agent.',
        workspace_dir=tmp_path,
        checkpointer=SqliteSaver(sqlite3.connect(tmp_path / f'svc-{index}.sqlite', check_same_thread=False)),
        interrupt_on={},
        use_skills=False,
    )
    return HarnessService(store, graph, account='default', provider='ollama', model='qwen3.5:4b'), store


def test_a_question_turn_and_its_answer_are_one_persisted_conversation(tmp_path):
    from ai_host.harness.control import ask_user_question

    replies = [
        AIMessage(
            content='',
            tool_calls=[
                {'name': 'ask_user_question', 'args': {'question': '用哪个数据集？', 'options': ['ds1']}, 'id': 'ask-1'}
            ],
        ),
        AIMessage(content='用 ds1'),
    ]
    service, store = _stack(tmp_path, replies, [ask_user_question])
    events = list(service.turn('帮我选一个数据集'))
    question = next(event for event in events if event['type'] == 'question')
    assert events[-1]['type'] == 'paused'
    conversation_id = service.conversation_id
    assert conversation_id.startswith('conv_')
    paused = store.list_turns(conversation_id, 'default')[0]
    assert paused['state'] == 'awaiting_user'

    resumed = list(service.answer(question['call_id'], 'ds1'))
    assert any(event['type'] == 'text' and event['text'] == '用 ds1' for event in resumed)
    turns = store.list_turns(conversation_id, 'default')
    assert len(turns) == 1 and turns[0]['state'] == 'settled'
    messages = store.list_messages(conversation_id)
    assert [row['role'] for row in messages] == ['user', 'assistant', 'assistant']
    # ONE block asked the question: the model's tool call, with the pending call it paused on kept
    # for the answer. Writing a second block showed two cards, and the answer only ever landed on
    # the first one, so a reload asked again.
    asking = [
        block
        for row in messages
        for block in (row.get('blocks') or [])
        if isinstance(block, dict) and block.get('type') == 'tool_use' and block.get('name') == 'ask_user_question'
    ]
    assert len(asking) == 1, 'the question is one tool block'
    assert asking[0]['id'] == 'ask-1'
    assert asking[0]['pending_id'] == question['call_id']
    answered = [
        block
        for row in messages
        for block in (row.get('blocks') or [])
        if isinstance(block, dict) and block.get('type') == 'tool_result'
    ]
    assert answered and answered[0]['tool_use_id'] == asking[0]['id'], 'the answer is addressed to that block'


def test_an_artifact_event_is_stamped_with_the_persisted_id(tmp_path):
    from ai_host.harness.control import present_artifact

    replies = [
        AIMessage(
            content='',
            tool_calls=[
                {
                    'name': 'present_artifact',
                    'args': {'kind': 'workflow', 'payload': {'nodes': [], 'connections': []}, 'summary': '空图'},
                    'id': 'art-1',
                }
            ],
        ),
        AIMessage(content='请应用'),
    ]
    service, store = _stack(tmp_path, replies, [present_artifact])
    events = list(service.turn('给我一个工作流'))
    artifact = next(event for event in events if event['type'] == 'artifact')['artifact']
    assert artifact['id'].startswith('art_')
    assert store.get_artifact(artifact['id'])['kind'] == 'workflow'


class _AuthenticationRejectedError(Exception):
    status_code = 401


class _FailingGraph:
    def stream(self, payload, config=None, stream_mode=None):
        raise _AuthenticationRejectedError('Error code: 401 - Invalid credential')
        yield  # pragma: no cover - a stream that never yields


def test_a_failed_model_call_settles_the_turn_instead_of_crashing_the_stream(tmp_path):
    """The gateway's 401 used to escape as HTTP 500 with no event; the turn must end interrupted
    and keep the catalogue's sentence, so the panel can show what the provider said."""
    from ai_host.harness.service import HarnessService
    from ai_host.manager import WorkspaceManager

    store = WorkspaceManager(str(tmp_path)).workspace('default').store
    service = HarnessService(store, _FailingGraph(), account='default', provider='opencode_zen', model='probe')
    events = list(service.turn('hello'))
    assert events[-1]['type'] == 'error'
    turn = store.list_turns(service.conversation_id, 'default')[0]
    assert turn['state'] == 'interrupted'
    assert turn['error'], 'the failure is recorded on the turn'
    assert [row['role'] for row in store.list_messages(service.conversation_id)] == ['user', 'assistant']
    assert service.runner is None, 'the ended generator must stop claiming the turn as its driver'


class _ThinkingGraph:
    """The engine's shape for a reasoning turn: the chain rides the chunk's extra kwargs."""

    def stream(self, payload, config=None, stream_mode=None):
        from langchain_core.messages import AIMessageChunk

        yield 'messages', (AIMessageChunk(content='', additional_kwargs={'reasoning_content': '先想'}), {})
        yield 'messages', (AIMessageChunk(content='', additional_kwargs={'reasoning_content': '再想'}), {})
        yield 'messages', (AIMessageChunk(content='答案'), {})
        yield 'updates', {}


def test_the_reasoning_chain_is_stored_once_and_shown(tmp_path):
    """The chain must persist as ONE reasoning block (a reload shows it collapsed under 深度思考),
    not one block per token and not only in the live stream."""
    from ai_host.harness.service import HarnessService
    from ai_host.manager import WorkspaceManager

    store = WorkspaceManager(str(tmp_path)).workspace('default').store
    service = HarnessService(store, _ThinkingGraph(), account='default', provider='deepseek', model='probe')
    events = list(service.turn('hello'))
    assert [event['type'] for event in events][:3] == ['thinking', 'thinking', 'text']
    blocks = store.list_messages(service.conversation_id)[-1]['blocks']
    reasoning = [block for block in blocks if block.get('type') == 'thinking']
    assert len(reasoning) == 1, 'consecutive reasoning deltas are one block'
    assert reasoning[0]['text'] == '先想再想'
    assert blocks[-1]['type'] == 'text' and blocks[-1]['text'] == '答案'
