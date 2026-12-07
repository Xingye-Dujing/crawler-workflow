"""The service that turns one message into a persisted turn, and one answer into its continuation."""

from __future__ import annotations

import sqlite3
import threading
import time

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


def _stack(tmp_path, replies, tools, index=0, agent_mode='build'):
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
    return (
        HarnessService(
            store,
            graph,
            account='default',
            provider='ollama',
            model='qwen3.5:4b',
            agent_mode=agent_mode,
        ),
        store,
    )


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

    from ai_host.harness.errors import HarnessError

    with pytest.raises(HarnessError) as stale:
        service.answer(question['call_id'], 'ds1')
    assert stale.value.key == 'ai.answerStale', 'one card is answered once'
    assert list(service.turn('下一句')), 'an answered turn no longer blocks the next turn'


def test_a_refused_resume_puts_the_card_back(tmp_path, monkeypatch):
    """The claim deletes the durable card BEFORE the runner resumes; a runner that cannot restore
    the interrupt then left the turn `awaiting_user` with a card nobody could see or answer again."""
    from ai_host.harness.control import ask_user_question
    from ai_host.harness.errors import HarnessError
    from ai_host.harness.runner import HarnessRunner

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
    conversation_id = service.conversation_id

    # A checkpoint that no longer holds the interrupt: the in-memory pending map cannot be rebuilt,
    # so `runner.answer` raises KeyError after the durable row was already claimed.
    monkeypatch.setattr(HarnessRunner, '_restore_pending', lambda self: None)
    with pytest.raises(HarnessError) as refused:
        service.answer(question['call_id'], 'ds1')
    assert refused.value.key == 'ai.answerStale'
    rows = store.pending_calls(conversation_id, 'default')
    assert [row['call_id'] for row in rows] == [question['call_id']], 'the card is answerable again'
    turn = store.list_turns(conversation_id, 'default')[0]
    assert turn['state'] == 'awaiting_user', 'the turn is still waiting, not silently dropped'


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


def test_a_reader_disconnect_does_not_stop_the_turn(tmp_path):
    """The HTTP reader is not the driver: closing it (switching chats, closing the panel) must not
    settle the turn as interrupted. The background driver finishes and persists its done event."""
    from ai.types import ToolSpec
    from ai_host.harness.tools import build_all

    gate = threading.Event()

    def slow(args, ctx):
        gate.wait(5)
        return {'ok': True}

    tool = build_all(
        {
            'slow_note': ToolSpec(
                'slow_note',
                'write one note',
                {'type': 'object', 'properties': {'x': {'type': 'string'}}},
                handler=slow,
            )
        }
    )
    replies = [
        AIMessage(content='', tool_calls=[{'name': 'slow_note', 'args': {'x': '1'}, 'id': 'c1'}]),
        AIMessage(content='完成'),
    ]
    service, store = _stack(tmp_path, replies, tool)

    reader = service.turn('开始')
    event = next(reader)
    while event['type'] != 'tool_start':
        event = next(reader)
    reader.close()
    gate.set()

    conversation_id = service.conversation_id
    deadline = time.time() + 10
    turn = {}
    while time.time() < deadline:
        turn = store.list_turns(conversation_id, 'default')[0]
        if turn['state'] in ('settled', 'interrupted'):
            break
        time.sleep(0.05)
    assert turn['state'] == 'settled', 'the turn must finish without a reader'
    assert any(row['type'] == 'done' for row in store.turn_events(turn['id']))


def test_a_second_turn_is_refused_while_one_is_running(tmp_path):
    from ai.types import ToolSpec
    from ai_host.harness.errors import HarnessError
    from ai_host.harness.tools import build_all

    gate = threading.Event()

    def slow(args, ctx):
        gate.wait(5)
        return {'ok': True}

    tool = build_all(
        {
            'slow_note': ToolSpec(
                'slow_note',
                'write one note',
                {'type': 'object', 'properties': {'x': {'type': 'string'}}},
                handler=slow,
            )
        }
    )
    replies = [
        AIMessage(content='', tool_calls=[{'name': 'slow_note', 'args': {'x': '1'}, 'id': 'c1'}]),
        AIMessage(content='完成'),
    ]
    service, store = _stack(tmp_path, replies, tool)
    reader = service.turn('开始')
    event = next(reader)
    while event['type'] != 'tool_start':
        event = next(reader)
    with pytest.raises(HarnessError) as refused:
        service.turn('第二句')
    assert refused.value.key == 'ai.turnRunning'
    reader.close()
    gate.set()
    deadline = time.time() + 10
    while time.time() < deadline:
        turn = store.list_turns(service.conversation_id, 'default')[0]
        if turn['state'] in ('settled', 'interrupted'):
            break
        time.sleep(0.05)
    gate.clear()
    assert service.turn('第三句') is not None


def test_a_tool_can_report_progress_into_the_turn_stream(tmp_path):
    from ai.types import ToolSpec
    from ai_host.harness.progress import reporter_for
    from ai_host.harness.tools import build_all

    assert reporter_for('outside') is None, 'no graph run means no writer'

    def working(args, ctx):
        ctx['report'](stage='working', done=1, total=2, note='一行输出')
        return {'ok': True}

    tool = build_all(
        {
            'working_note': ToolSpec(
                'working_note',
                'report while working',
                {'type': 'object', 'properties': {'x': {'type': 'string'}}},
                handler=working,
            )
        }
    )
    replies = [
        AIMessage(content='', tool_calls=[{'name': 'working_note', 'args': {'x': '1'}, 'id': 'c1'}]),
        AIMessage(content='完成'),
    ]
    service, _store = _stack(tmp_path, replies, tool)
    events = list(service.turn('开始'))
    progress = [event for event in events if event['type'] == 'tool_progress']
    assert progress and progress[0]['tool'] == 'working_note'
    assert progress[0]['done'] == 1 and progress[0]['total'] == 2
    assert progress[0]['note'] == '一行输出'
    assert events[-1]['type'] == 'done'


def test_a_turn_reports_its_token_usage(tmp_path):
    replies = [
        AIMessage(
            content='完成',
            usage_metadata={'input_tokens': 10, 'output_tokens': 5, 'total_tokens': 15},
        )
    ]
    service, store = _stack(tmp_path, replies, [])
    events = list(service.turn('hello'))
    usage = next(event for event in events if event['type'] == 'usage')['usage']
    assert usage['prompt_tokens'] == 10 and usage['completion_tokens'] == 5
    assert usage['total_tokens'] == 15
    totals = store.token_usage(account='default', conversation_id=service.conversation_id)
    assert totals['tokens'] == 15
    message = store.list_messages(service.conversation_id)[-1]
    assert message['meta']['usage']['total_tokens'] == 15, 'the receipt survives a reload'


def test_a_branch_copies_the_transcript_and_seeds_a_new_thread(tmp_path):
    replies = [AIMessage(content='答一'), AIMessage(content='答二')]
    service, store = _stack(tmp_path, replies, [])
    list(service.turn('问一'))
    list(service.turn('问二'))
    messages = store.list_messages(service.conversation_id)
    branch_point = messages[2]['id']
    result = service.branch(branch_point)
    new_id = result['conversation']['id']
    assert new_id != service.conversation_id
    copied = store.list_messages(new_id)
    assert [row['role'] for row in copied] == ['user', 'assistant']
    config = {'configurable': {'thread_id': f'default:{new_id}'}}
    seeded = service.graph.get_state(config).values['messages']
    assert any('问一' in str(getattr(message, 'content', '')) for message in seeded)
    assert service.store.list_messages(service.conversation_id) == messages, 'the source is untouched'

    branched = type(service)(store, service.graph, account='default', conversation_id=new_id)
    list(branched.turn('问三'))
    after = service.graph.get_state(config).values['messages']
    assert any('问三' in str(getattr(message, 'content', '')) for message in after)
    assert store.list_messages(new_id)[-2]['role'] == 'user'


def test_plan_mode_refuses_a_write_tool_but_keeps_reading(tmp_path):
    from ai.types import ToolSpec
    from ai_host.harness.tools import build_all

    writes = []
    reads = []

    def write(args, ctx):
        writes.append(args)
        return {'ok': True}

    def read(args, ctx):
        reads.append(args)
        return {'ok': True}

    tools = build_all(
        {
            'write_note': ToolSpec(
                'write_note',
                'write',
                {'type': 'object', 'properties': {}},
                handler=write,
                permission='write:project',
            ),
            'read_note': ToolSpec(
                'read_note',
                'read',
                {'type': 'object', 'properties': {}},
                handler=read,
                permission='read:project',
            ),
        }
    )
    replies = [
        AIMessage(content='', tool_calls=[{'name': 'write_note', 'args': {}, 'id': 'w1'}]),
        AIMessage(content='', tool_calls=[{'name': 'read_note', 'args': {}, 'id': 'r1'}]),
        AIMessage(content='完成'),
    ]
    service, _store = _stack(tmp_path, replies, tools, agent_mode='plan')
    events = list(service.turn('开始'))
    results = [event for event in events if event['type'] == 'tool_result']
    assert not writes, 'the write handler never runs in plan mode'
    assert reads, 'reading stays available'
    refused = next(event for event in results if event.get('tool') == 'write_note')
    assert refused['ok'] is True and '计划模式' in str(refused.get('content'))
    assert 'refused' in str(refused.get('content'))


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
