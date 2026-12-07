"""A harness turn projected into the store the panel reads.

The store here is the real one, in a temporary account: these cases measure the join between the new
engine's events and the panel's transcript, not a mock of it.
"""

from __future__ import annotations

import pytest

pytest.importorskip('deepagents')
pytest.importorskip('langgraph')

pytestmark = pytest.mark.unit


@pytest.fixture
def workspace(tmp_path):
    from ai_host.manager import WorkspaceManager

    return WorkspaceManager(str(tmp_path)).workspace('default')


def test_a_turn_becomes_an_event_log_and_one_assistant_message(workspace):
    from ai_host.harness.projector import Projector

    projector = Projector(workspace.store, account='default', title='投影测试', provider='ollama', model='qwen3.5:4b')
    turn_id = projector.start_turn('你好')
    for event in (
        {'type': 'text', 'text': '在'},
        {'type': 'text', 'text': '的'},
        {'type': 'tool_start', 'call_id': 'c1', 'tool': 'dataset_query', 'arguments': {'dataset_id': 'ds1'}},
        {'type': 'tool_result', 'call_id': 'c1', 'ok': True, 'content': {'rows': 3}},
        {'type': 'done'},
    ):
        projector.record(event)

    events = workspace.store.turn_events(turn_id)
    assert [row['seq'] for row in events] == [1, 2, 3, 4, 5]
    assert [row['type'] for row in events] == ['text', 'text', 'tool_start', 'tool_result', 'done']

    messages = workspace.store.list_messages(projector.conversation_id)
    assert [row['role'] for row in messages] == ['user', 'assistant']
    blocks = messages[-1]['blocks']
    assert blocks[0] == {'type': 'text', 'text': '在的'}
    assert blocks[1]['type'] == 'tool_use' and blocks[1]['id'] == 'c1'
    assert blocks[2]['type'] == 'tool_result' and blocks[2]['is_error'] is False
    assert workspace.store.get_turn(turn_id)['state'] == 'settled'


def test_a_paused_turn_records_the_state_and_the_pending_card(workspace):
    from ai_host.harness.projector import Projector

    projector = Projector(workspace.store, account='default', title='等用户')
    turn_id = projector.start_turn('帮我选一个')
    questions = [{'id': 'q1', 'header': '选择', 'question': '用哪个数据集？', 'options': [], 'allow_custom': True}]
    projector.record({'type': 'question', 'call_id': 'q1', 'questions': questions})
    projector.record({'type': 'paused', 'reason': 'question'})
    projector.pending('q1', questions)

    assert workspace.store.get_turn(turn_id)['state'] == 'awaiting_user'
    pending = workspace.store.pending_calls(projector.conversation_id, 'default')
    assert [row['call_id'] for row in pending] == ['q1']
    assert pending[0]['args']['questions'] == questions


def test_an_artifact_is_saved_so_apply_has_something_to_apply(workspace):
    from ai_host.harness.projector import Projector

    projector = Projector(workspace.store, account='default', title='产物')
    projector.start_turn('给我一个工作流')
    row = projector.artifact('workflow', {'nodes': [], 'connections': []})
    assert row['id']
    assert workspace.store.get_artifact(row['id'])['kind'] == 'workflow'


def test_a_partial_answer_is_on_disk_before_the_turn_settles(workspace):
    """A crash between tokens must leave the half answer, not a user message with no reply."""
    from ai_host.harness.projector import Projector

    projector = Projector(workspace.store, account='default', title='半截')
    projector.start_turn('说说')
    projector.record({'type': 'text', 'text': '还在写'})

    row = workspace.store.list_messages(projector.conversation_id)[-1]
    assert row['status'] == 'streaming'
    assert row['blocks'][0]['text'] == '还在写'

    workspace.store.settle_streams(projector.conversation_id)
    row = workspace.store.list_messages(projector.conversation_id)[-1]
    assert row['status'] == 'interrupted'


def test_a_question_keeps_the_tools_own_arguments(workspace):
    """The consent card reads `summary`/`detail`; replacing the input lost what was being approved."""
    from ai_host.harness.projector import Projector

    projector = Projector(workspace.store, account='default', title='审批')
    projector.start_turn('删掉它')
    projector.record(
        {
            'type': 'tool_start',
            'call_id': 'c1',
            'tool': 'request_approval',
            'arguments': {'summary': '删除文件 a.txt', 'detail': {'path': 'a.txt'}},
        }
    )
    projector.record(
        {
            'type': 'question',
            'call_id': 'q1',
            'tool_call_id': 'c1',
            'questions': [{'id': 'q1', 'question': '允许吗？'}],
        }
    )
    block = workspace.store.list_messages(projector.conversation_id)[-1]['blocks'][0]
    assert block['input']['summary'] == '删除文件 a.txt'
    assert block['input']['detail'] == {'path': 'a.txt'}
    assert block['input']['questions'][0]['id'] == 'q1'
    assert block['pending_id'] == 'q1'


def test_a_stopped_turn_keeps_its_word(workspace):
    from ai_host.harness.projector import Projector

    projector = Projector(workspace.store, account='default', title='停止')
    projector.start_turn('写长一点')
    projector.record({'type': 'text', 'text': '一半'})
    projector.record({'type': 'paused', 'reason': 'stopped'})

    row = workspace.store.list_messages(projector.conversation_id)[-1]
    assert row['meta']['stop_reason'] == 'stopped'
