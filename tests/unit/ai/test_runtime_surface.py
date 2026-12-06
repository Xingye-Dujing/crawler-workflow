"""The surface an external agent gets: read-only tools, the artifact proposal, and its session id.

An external agent runs on the same operation registry as every host, so the only new facts are the
two this turn adds — the read-only profile and ``present_artifact`` — plus the storage key that lets
the next turn reattach instead of replaying the transcript.
"""

import pytest
from ai.agents import artifacts, consent
from ai_host.store import Store

from services import mcp

pytestmark = pytest.mark.unit


def _names(rows) -> set:
    return {str(row.get('name') or '') for row in rows}


def test_the_read_profile_hides_every_writing_tool():
    names = _names(mcp.tools('', 'read'))
    assert 'dataset_peek' in names
    assert 'workflow_run' not in names and 'export_delete' not in names
    full = _names(mcp.tools('', ''))
    assert 'workflow_run' in full


def test_project_scope_offers_project_writes_but_not_spending_or_deleting():
    consent.arm('turn_p', 'project')
    try:
        names = _names(mcp.tools('turn_p'))
        assert 'canvas_add_node' in names and 'dataset_peek' in names
        assert 'workflow_run' not in names and 'export_delete' not in names and 'run_cmd' not in names
    finally:
        consent.forget('turn_p')


def test_full_scope_offers_every_tool_and_treats_the_turn_as_consent():
    consent.arm('turn_f', 'full')
    try:
        names = _names(mcp.tools('turn_f'))
        assert {'workflow_run', 'export_delete', 'run_cmd', 'canvas_add_node'} <= names
        run_op = mcp._operations().by_tool_name('workflow_run')
        assert mcp._consented(run_op, 'full') is True
        assert mcp._consented(run_op, 'project') is False
    finally:
        consent.forget('turn_f')


def test_a_turn_scope_ends_with_the_turn():
    consent.arm('turn_x', 'full')
    assert consent.scope('turn_x') == 'full'
    consent.forget('turn_x')
    assert consent.scope('turn_x') == ''


def test_a_scoped_turn_cannot_call_a_tool_outside_its_scope():
    consent.arm('turn_r', 'read')
    try:
        answer = mcp.call_tool('workflow_run', {'name': 'x'}, turn='turn_r')
        assert answer['isError'] is True
        assert 'workflow_run' in answer['content'][0]['text']
    finally:
        consent.forget('turn_r')


def test_a_write_call_under_the_read_profile_is_a_named_refusal():
    answer = mcp.call_tool('workflow_run', {'name': 'x'}, profile='read')
    assert answer['isError'] is True
    assert 'workflow_run' in answer['content'][0]['text']


def test_a_turn_gets_present_artifact_and_a_host_does_not():
    assert 'present_artifact' in _names(mcp.tools('turn_1'))
    assert 'present_artifact' not in _names(mcp.tools(''))


def test_present_artifact_queues_the_proposal_for_the_turn():
    artifacts.forget('turn_9')
    answer = mcp.call_tool(
        'present_artifact',
        {'kind': 'memory', 'payload': {'text': 'a fact'}, 'summary': 'one line'},
        turn='turn_9',
    )
    assert not answer.get('isError')
    queued = artifacts.drain('turn_9')
    assert queued == [{'kind': 'memory', 'payload': {'text': 'a fact'}, 'summary': 'one line'}]
    assert artifacts.drain('turn_9') == []


def test_present_artifact_outside_a_turn_is_refused_not_queued():
    answer = mcp.call_tool('present_artifact', {'kind': 'memory', 'payload': {}}, turn='')
    assert answer['isError'] is True


def test_the_handshake_lists_the_profile_it_was_asked_for():
    listed = mcp.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list', 'params': {}}, profile='read')
    names = _names(listed['result']['tools'])
    assert 'workflow_run' not in names


def test_a_conversation_remembers_its_runtime_scope_and_session(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    try:
        conversation = store.create_conversation('a1', title='t')
        store.set_conversation_runtime(conversation['id'], 'a1', 'opencode', 'project')
        row = store.get_conversation(conversation['id'], 'a1')
        assert row['runtime'] == 'opencode' and row['scope'] == 'project'

        store.create_turn('turn_1', conversation['id'], 'a1', provider='opencode', model='')
        store.set_turn_runtime_session('turn_1', 'ses_1')
        assert store.last_runtime_session(conversation['id'], 'a1', 'opencode') == 'ses_1'
        # A different runtime must never inherit another CLI's session id.
        assert store.last_runtime_session(conversation['id'], 'a1', 'codebuddy') == ''
    finally:
        store.close()
