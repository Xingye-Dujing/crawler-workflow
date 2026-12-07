"""Parity gaps the engine swap left: an explicit skill is pinned, and approval is a real pause.

The old engine offered these as product verbs. The harness exposes skills for the model to choose
and ``interrupt_on`` for a declared tool surface; the product still needs "this turn uses THIS
skill" and "ask before a risky write", so both are expressed on top of the generic primitives.
"""

from __future__ import annotations

import sqlite3

import pytest

pytest.importorskip('deepagents')
pytest.importorskip('langgraph')

from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite import SqliteSaver

pytestmark = pytest.mark.unit


class ScriptedChat:
    """The same scripted model the engine tests use: no provider is contacted."""

    def __new__(cls, *args, replies=(), index=0, **kwargs):
        from langchain_core.language_models.chat_models import BaseChatModel
        from langchain_core.outputs import ChatGeneration, ChatResult

        class _Chat(BaseChatModel):
            state: int = 0

            @property
            def _llm_type(self) -> str:
                return 'scripted-parity'

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                reply = replies[min(self.state, len(replies) - 1)]
                self.state += 1
                return ChatResult(generations=[ChatGeneration(message=reply)])

            def bind_tools(self, tools, **kwargs):
                return self

        chat = _Chat()
        chat.state = index
        return chat


def _graph(tmp_path, replies, tools):
    from ai_host.harness.graph import build

    return build(
        model=ScriptedChat(replies=replies),
        tools=tools,
        system_prompt='You are a test agent.',
        workspace_dir=tmp_path,
        checkpointer=SqliteSaver(sqlite3.connect(tmp_path / 'cp.sqlite', check_same_thread=False)),
        interrupt_on={},
        use_skills=False,
    )


def test_an_explicit_skill_body_is_pinned_into_the_turn():
    from ai_host.harness.runner import HarnessRunner

    runner = HarnessRunner(None, 'thread-pinned')
    seen = []
    runner._run = lambda payload: seen.append(payload) or iter(())

    list(runner.ask('start', pinned=[('workflow', 'SKILL BODY')]))

    content = seen[0]['messages'][0]['content']
    assert 'SKILL BODY' in content
    assert content.rstrip().endswith('start'), 'the user text must stay last'


def test_request_approval_pauses_and_reports_the_decision(tmp_path):
    from ai_host.harness.control import request_approval
    from ai_host.harness.runner import HarnessRunner

    replies = [
        AIMessage(
            content='',
            tool_calls=[
                {
                    'name': 'request_approval',
                    'args': {'summary': '写入文件', 'detail': {'path': 'a.csv'}},
                    'id': 'ap-1',
                }
            ],
        ),
        AIMessage(content='写完了'),
    ]
    runner = HarnessRunner(_graph(tmp_path, replies, [request_approval]), 'thread-approval')

    events = list(runner.ask('写文件'))
    question = next(event for event in events if event['type'] == 'question')
    card = question['questions'][0]
    assert card['kind'] == 'approval'
    assert [option['value'] for option in card['options']] == ['approve', 'deny']
    assert events[-1]['type'] == 'paused'

    resumed = list(runner.answer(question['call_id'], '允许一次'))
    assert any(event['type'] == 'text' and event['text'] == '写完了' for event in resumed)


@pytest.mark.parametrize(
    ('value', 'allowed'),
    [
        ('允许一次', True),
        ('批准', True),
        ('拒绝', False),
        ('deny', False),
        ([{'id': 'q', 'selected': ['允许一次']}], True),
        ([{'id': 'q', 'selected': ['拒绝']}], False),
        ([], False),
        ({'approved': True}, True),
        ({'approved': False}, False),
    ],
)
def test_the_approval_verdict_folds_both_answer_shapes(value, allowed):
    from ai_host.harness.control import approval_verdict

    assert approval_verdict(value) is allowed


def test_an_unknown_pinned_skill_is_refused_by_name(tmp_path):
    from ai_host.harness.errors import HarnessError
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    facade = HarnessWorkspace(None, 'u_0123456789ab', store=store)

    with pytest.raises(HarnessError) as caught:
        facade._pinned_skills(['no-such-skill'])

    assert caught.value.key == 'skill.unknown'


def test_a_known_pinned_skill_carries_its_body(tmp_path):
    from ai_host.harness.workspace import HarnessWorkspace
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    facade = HarnessWorkspace(None, 'u_0123456789ab', store=store)

    pinned = facade._pinned_skills(['workflow'])

    assert [skill_id for skill_id, _body in pinned] == ['workflow']
    assert pinned[0][1].strip(), 'the skill body must not be empty'
