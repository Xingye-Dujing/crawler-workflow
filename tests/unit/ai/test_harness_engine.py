"""The new harness: one tool call, one approval, one resume across a fresh graph.

No model is called over the network. A scripted chat model returns exactly the messages a real turn
would produce, so the cases measure the wiring — tool conversion, the interrupt, the event projection
and the checkpoint — rather than a provider.
"""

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
    """A model whose replies are a list; `index` lets a second graph continue the same script."""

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


def _spec(handler, name='demo_write'):
    from ai.types import ToolSpec

    return ToolSpec(
        name,
        'Write one demo row so the harness has a real tool to call and to approve.',
        {
            'type': 'object',
            'properties': {'x': {'type': 'string'}},
            'required': ['x'],
        },
        handler=handler,
        permission='write:project',
    )


def _script():
    return [
        AIMessage(content='', tool_calls=[{'name': 'demo_write', 'args': {'x': '1'}, 'id': 'call-1'}]),
        AIMessage(content='写好了'),
    ]


def _graph(tmp_path, handler, checkpointer, index=0):
    from ai_host.harness.graph import build
    from ai_host.harness.tools import build_all

    tools = build_all({'demo_write': _spec(handler)})
    return build(
        model=ScriptedChat(replies=_script(), index=index),
        tools=tools,
        system_prompt='You are a test agent.',
        workspace_dir=tmp_path,
        checkpointer=checkpointer,
        interrupt_on={'demo_write': True},
        use_skills=False,
    )


def test_a_product_tool_keeps_the_handler_contract():
    from ai_host.harness.tools import bind_context, build_all, reset_context

    seen = {}

    def handler(args, ctx):
        seen.update({'args': args, 'ctx': ctx})
        return {'ok': True}

    tools = {tool.name: tool for tool in build_all({'demo_write': _spec(handler)})}
    token = bind_context({'account': 'a1'})
    try:
        assert tools['demo_write'].invoke({'x': '1'}) == {'ok': True}
    finally:
        reset_context(token)
    assert seen == {'args': {'x': '1'}, 'ctx': {'account': 'a1'}}


def test_skill_md_is_rendered_once_and_is_idempotent(tmp_path):
    from ai import skills as product_skills
    from ai_host.harness import skills as markdown

    changed = markdown.sync(tmp_path, product_skills.BUILTIN)
    assert 'workflow' in changed
    text = (tmp_path / 'skills' / 'workflow' / 'SKILL.md').read_text(encoding='utf-8')
    assert text.startswith('---\nname: "workflow"')
    assert 'include_tools:' in text and 'dataset_query' in text
    assert markdown.sync(tmp_path, product_skills.BUILTIN) == []


def test_an_underscored_skill_is_filed_under_the_name_the_framework_reads(tmp_path):
    """The directory IS the skill name: `model_tuning/` holding `name: "model-tuning"` made the
    framework print a spec warning for every such skill on every start."""
    from ai import skills as product_skills
    from ai_host.harness import skills as markdown

    underscored = [key for key in product_skills.BUILTIN if '_' in key]
    assert underscored, 'the product catalogue still has an underscored id to pin this'
    markdown.sync(tmp_path, product_skills.BUILTIN)

    for skill_id in underscored:
        hyphenated = skill_id.replace('_', '-')
        text = (tmp_path / 'skills' / hyphenated / 'SKILL.md').read_text(encoding='utf-8')
        assert f'name: "{hyphenated}"' in text
        assert not (tmp_path / 'skills' / skill_id).exists(), 'the old folder must not be discovered too'


def test_a_legacy_underscore_folder_is_removed_by_the_next_sync(tmp_path):
    from ai import skills as product_skills
    from ai_host.harness import skills as markdown

    legacy = tmp_path / 'skills' / 'model_tuning'
    legacy.mkdir(parents=True)
    (legacy / 'SKILL.md').write_text('---\nname: "model-tuning"\n---\n', encoding='utf-8')
    markdown.sync(tmp_path, product_skills.BUILTIN)
    assert not legacy.exists()
    assert (tmp_path / 'skills' / 'model-tuning' / 'SKILL.md').is_file()


def test_a_tool_message_is_not_also_emitted_as_assistant_text():
    """`stream_mode='messages'` yields each ToolMessage too; its content is the `tool_result` block
    from `updates`. Emitting it as text printed the same JSON twice: once in the card, once as a
    raw paragraph under it."""
    from ai_host.harness.runner import HarnessRunner
    from langchain_core.messages import ToolMessage

    class Graph:
        def stream(self, _payload, config=None, stream_mode=None):
            yield 'messages', (ToolMessage(content='{"open": true}', tool_call_id='c1', name='workflow_current'), {})
            yield 'updates', {'tools': {'messages': []}}

    runner = object.__new__(HarnessRunner)
    runner.graph = Graph()
    runner.max_tool_result_chars = 0
    runner._stopped = False
    runner._cancel = None
    runner.turn_id = ''
    runner.thread_id = 't1'

    assert list(runner._stream({})) == [{'type': 'done', 'stop_reason': 'stop'}]


def test_a_stop_that_lands_before_the_first_chunk_is_not_lost():
    from ai_host.harness.runner import HarnessRunner

    runner = object.__new__(HarnessRunner)
    runner.graph = object()
    runner._stopped = True
    assert list(runner._stream({})) == [{'type': 'paused', 'reason': 'stopped'}]


def test_a_truncated_answer_reports_max_tokens():
    from ai_host.harness.runner import HarnessRunner

    class Token:
        id = 'm1'
        content = 'half'
        additional_kwargs = {}
        tool_call_chunks = []
        usage_metadata = None
        response_metadata = {'finish_reason': 'length'}

    class Graph:
        def stream(self, _payload, config=None, stream_mode=None):
            yield 'messages', (Token(), {})

    runner = object.__new__(HarnessRunner)
    runner.graph = Graph()
    runner._usage_calls = {}
    runner._finish_reason = ''
    runner._stopped = False
    runner.thread_id = 't1'
    runner.turn_id = ''
    events = list(runner._stream({}))
    assert events[-1] == {'type': 'done', 'stop_reason': 'max_tokens'}


def test_token_usage_sums_across_model_calls():
    from ai_host.harness.runner import HarnessRunner

    class Token:
        content = ''
        additional_kwargs = {}
        tool_call_chunks = []
        response_metadata = {}

        def __init__(self, identifier, prompt, completion):
            self.id = identifier
            self.usage_metadata = {
                'input_tokens': prompt,
                'output_tokens': completion,
                'total_tokens': prompt + completion,
            }

    class Graph:
        def stream(self, _payload, config=None, stream_mode=None):
            yield 'messages', (Token('a', 10, 5), {})
            yield 'messages', (Token('b', 3, 2), {})

    runner = object.__new__(HarnessRunner)
    runner.graph = Graph()
    runner._usage_calls = {}
    runner._finish_reason = ''
    runner._stopped = False
    runner.thread_id = 't1'
    runner.turn_id = ''
    runner.context_window = 0
    events = list(runner._stream({}))
    usage = next(event for event in events if event['type'] == 'usage')['usage']
    assert usage['prompt_tokens'] == 13
    assert usage['completion_tokens'] == 7


def test_a_batch_approval_folds_every_action():
    from ai_host.harness.runner import HarnessRunner

    pending = {'kind': 'approval', 'count': 2, 'group': ['a', 'b']}
    assert HarnessRunner._decisions(pending, 'approve') == [
        {'type': 'approve'},
        {'type': 'approve'},
    ]
    rows = [
        {'id': 'a', 'selected': ['批准']},
        {'id': 'b', 'selected': ['拒绝']},
    ]
    assert HarnessRunner._decisions(pending, rows) == [
        {'type': 'approve'},
        {'type': 'reject'},
    ]


def test_a_tool_call_being_written_is_named_before_it_starts():
    """The model streams a tool call as a name plus argument fragments; the panel needs the name
    while it waits, and ``present_artifact``'s kind once it is readable. The arguments themselves
    stay off the wire."""
    from ai_host.harness.runner import HarnessRunner
    from langchain_core.messages import AIMessageChunk

    class Graph:
        def stream(self, _payload, config=None, stream_mode=None):
            yield (
                'messages',
                (
                    AIMessageChunk(
                        content='',
                        tool_call_chunks=[
                            {'name': 'present_artifact', 'args': '{"kind": "workf', 'index': 0, 'id': 'c1'}
                        ],
                    ),
                    {},
                ),
            )
            yield (
                'messages',
                (
                    AIMessageChunk(
                        content='',
                        tool_call_chunks=[{'name': None, 'args': 'low_draft", "payload": {}}', 'index': 0, 'id': None}],
                    ),
                    {},
                ),
            )
            # The call completes, then the next model call reuses index 0 for another tool.
            yield (
                'updates',
                {
                    'tools': {
                        'messages': [
                            AIMessage(content='', tool_calls=[{'id': 'c1', 'name': 'present_artifact', 'args': {}}])
                        ]
                    }
                },
            )
            yield (
                'messages',
                (
                    AIMessageChunk(
                        content='',
                        tool_call_chunks=[{'name': 'ask_user_question', 'args': '{"ques', 'index': 0, 'id': 'c2'}],
                    ),
                    {},
                ),
            )
            yield 'updates', {'tools': {'messages': []}}

    runner = object.__new__(HarnessRunner)
    runner.graph = Graph()
    runner.max_tool_result_chars = 0
    runner._stopped = False
    runner._cancel = None
    runner.turn_id = ''
    runner.thread_id = 't1'

    drafts = [event for event in runner._stream({}) if event['type'] == 'tool_draft']
    assert drafts[0] == {'type': 'tool_draft', 'tool': 'present_artifact'}
    assert {'type': 'tool_draft', 'tool': 'present_artifact', 'kind': 'workflow_draft'} in drafts
    assert drafts[-1] == {'type': 'tool_draft', 'tool': 'ask_user_question'}, (
        'a later call reusing the same index is announced as its own draft'
    )
    assert all('args' not in event for event in drafts), 'the partial arguments never leave the server'


def test_one_turn_calls_a_tool_only_after_approval(tmp_path):
    from ai_host.harness.runner import HarnessRunner

    calls = []

    def handler(args, ctx):
        calls.append(args)
        return {'ok': True}

    graph = _graph(tmp_path, handler, SqliteSaver(sqlite3.connect(tmp_path / 'cp.sqlite', check_same_thread=False)))
    runner = HarnessRunner(graph, 'thread-1')
    events = list(runner.ask('写一条'))

    kinds = [event['type'] for event in events]
    assert 'tool_start' in kinds
    assert 'question' in kinds and 'paused' in kinds
    assert calls == [], 'the tool must not run before the approval'
    call_id = next(event['call_id'] for event in events if event['type'] == 'question')

    resumed = list(runner.answer(call_id, 'approve'))
    assert calls == [{'x': '1'}]
    assert any(event['type'] == 'text' and event['text'] == '写好了' for event in resumed)
    assert resumed[-1]['type'] == 'done'


def test_a_new_graph_can_resume_the_pending_approval(tmp_path):
    from ai_host.harness.runner import HarnessRunner

    calls = []

    def handler(args, ctx):
        calls.append(args)
        return {'ok': True}

    db = tmp_path / 'cp.sqlite'
    first = _graph(tmp_path, handler, SqliteSaver(sqlite3.connect(db, check_same_thread=False)))
    events = list(HarnessRunner(first, 'thread-2').ask('写一条'))
    call_id = next(event['call_id'] for event in events if event['type'] == 'question')
    assert calls == []

    second = _graph(tmp_path, handler, SqliteSaver(sqlite3.connect(db, check_same_thread=False)), index=1)
    resumed = list(HarnessRunner(second, 'thread-2').answer(call_id, 'approve'))
    assert calls == [{'x': '1'}], 'a brand-new graph must still find and execute the approved call'
    assert any(event['type'] == 'text' and event['text'] == '写好了' for event in resumed)


def _control_graph(tmp_path, replies, tools, index=0):
    from ai_host.harness.graph import build

    return build(
        model=ScriptedChat(replies=replies, index=index),
        tools=tools,
        system_prompt='You are a test agent.',
        workspace_dir=tmp_path,
        checkpointer=SqliteSaver(sqlite3.connect(tmp_path / f'cp-{index}.sqlite', check_same_thread=False)),
        interrupt_on={},
        use_skills=False,
    )


def test_asking_the_user_pauses_and_the_answer_returns(tmp_path):
    from ai_host.harness.control import ask_user_question
    from ai_host.harness.runner import HarnessRunner

    replies = [
        AIMessage(
            content='',
            tool_calls=[
                {
                    'name': 'ask_user_question',
                    'args': {'question': '用哪个数据集？', 'options': ['ds1', 'ds2']},
                    'id': 'ask-1',
                }
            ],
        ),
        AIMessage(content='用 ds1'),
    ]
    runner = HarnessRunner(_control_graph(tmp_path, replies, [ask_user_question]), 'thread-ask')
    events = list(runner.ask('帮我选一个数据集'))
    question = next(event for event in events if event['type'] == 'question')
    assert question['questions'][0]['question'] == '用哪个数据集？'
    assert question['questions'][0]['options'] == ['ds1', 'ds2']
    assert events[-1]['type'] == 'paused'

    resumed = list(runner.answer(question['call_id'], 'ds1'))
    assert any(event['type'] == 'text' and event['text'] == '用 ds1' for event in resumed)


def test_a_plan_is_a_card_not_a_tool_result(tmp_path):
    from ai_host.harness.control import update_plan
    from ai_host.harness.runner import HarnessRunner

    replies = [
        AIMessage(
            content='',
            tool_calls=[{'name': 'update_plan', 'args': {'steps': ['读数据', '出图']}, 'id': 'plan-1'}],
        ),
        AIMessage(content='计划如上'),
    ]
    events = list(HarnessRunner(_control_graph(tmp_path, replies, [update_plan]), 'thread-plan').ask('做个图'))
    plan = next(event for event in events if event['type'] == 'plan')
    assert plan['steps'] == ['读数据', '出图']
    assert not any(event['type'] == 'tool_result' for event in events)


def test_an_artifact_is_a_card_not_a_tool_result(tmp_path):
    from ai_host.harness.control import present_artifact
    from ai_host.harness.runner import HarnessRunner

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
    events = list(
        HarnessRunner(_control_graph(tmp_path, replies, [present_artifact]), 'thread-art').ask('给我一个工作流')
    )
    artifact = next(event for event in events if event['type'] == 'artifact')
    assert artifact['artifact']['kind'] == 'workflow'
    assert artifact['artifact']['summary'] == '空图'
    assert not any(event['type'] == 'tool_result' for event in events)


class _AuthenticationRejectedError(Exception):
    """The shape LangChain raises for a gateway 401 (it names the failure by class)."""

    status_code = 401


class _FailingGraph:
    """A graph whose first model call fails the way a real provider 401 does."""

    def stream(self, payload, config=None, stream_mode=None):
        raise _AuthenticationRejectedError('Error code: 401 - Invalid credential')


def test_a_provider_rejection_is_one_error_event_not_a_five_hundred():
    """A 401 used to escape the event generator, so the SSE never started and Flask answered a
    bare 500. The turn must end with the catalogue's own sentence instead."""
    from ai_host.harness.runner import HarnessRunner

    events = list(HarnessRunner(_FailingGraph(), 'thread-rejected').ask('hello'))
    assert events[-1]['type'] == 'error'
    assert events[-1]['key'] == 'ai.unauthorized'
    assert events[-1]['status'] == 401
    assert events[-1]['message'] and events[-1]['message'] != 'ai.unauthorized', 'the sentence is localized'


class _ThinkingGraph:
    """The shape the engine streams for a reasoning turn: a chain chunk, then its answer."""

    def stream(self, payload, config=None, stream_mode=None):
        from langchain_core.messages import AIMessageChunk

        yield 'messages', (AIMessageChunk(content='', additional_kwargs={'reasoning_content': '先算一下'}), {})
        yield 'messages', (AIMessageChunk(content='答案'), {})
        yield 'updates', {}


def test_the_chain_of_thought_is_its_own_event():
    """Providers put the chain in the chunk's extra kwargs, not in its content; reading only the
    content is why the panel never showed a reasoning block."""
    from ai_host.harness.runner import HarnessRunner

    events = list(HarnessRunner(_ThinkingGraph(), 'thread-think').ask('你好'))
    assert [event['type'] for event in events] == ['thinking', 'text', 'done']
    assert events[0]['text'] == '先算一下'
    assert events[1]['text'] == '答案'
