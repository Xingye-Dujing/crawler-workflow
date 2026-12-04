"""Incremental canvas edits, and the same verbs through the MCP surface.

The point of these verbs is that one edit never rewrites the nodes it did not name. Each case below
starts from a two-node canvas, changes exactly one thing, and reads the file back.
"""

import json

import pytest
from ai.errors import AIError

pytestmark = pytest.mark.unit


def _payload():
    return {
        'nodes': [
            {'id': 'upload-1', 'type': 'upload', 'x': 0, 'y': 0, 'title': 'Load', 'params': {'dataset_id': 'ds1'}},
            {'id': 'output-1', 'type': 'output', 'x': 200, 'y': 0, 'title': 'Save', 'params': {}},
        ],
        'connections': [{'from': 'upload-1', 'to': 'output-1'}],
        'settings': {},
    }


@pytest.fixture
def manager(tmp_path):
    from services.workflows.manager import WorkflowManager

    row = WorkflowManager(str(tmp_path))
    row.save('demo', _payload())
    return row


@pytest.fixture
def wired(monkeypatch, manager):
    monkeypatch.setattr('ai.tools.canvas._manager', lambda: manager)
    yield manager


def _saved(manager, name='demo'):
    with open(manager.path_for(name), encoding='utf-8') as handle:
        return json.load(handle)


def test_add_seeds_the_type_and_returns_the_new_node_id(wired):
    from ai import tools

    answer = tools.tool_canvas_add_node({'name': 'demo', 'type': 'name'}, {})
    assert answer['node']['id'] == 'node-0'
    assert answer['node']['type'] == 'name'
    assert answer['node_count'] == 3
    saved = _saved(wired)
    assert [node['id'] for node in saved['nodes']] == ['upload-1', 'output-1', 'node-0']
    assert saved['nodes'][-1]['params'] == {'workflow_name': '', 'layout_order': ''}


def test_add_refuses_a_type_the_engine_does_not_have(wired):
    from ai import tools

    with pytest.raises(AIError) as refused:
        tools.tool_canvas_add_node({'name': 'demo', 'type': '分析'}, {})
    assert refused.value.key == 'ai.toolRefused'
    assert len(_saved(wired)['nodes']) == 2


def test_update_merges_params_and_leaves_other_nodes_alone(wired):
    from ai import tools

    answer = tools.tool_canvas_update_node(
        {'name': 'demo', 'node_id': 'upload-1', 'title': 'Read CSV', 'params': {'dataset_id': 'ds2'}}, {}
    )
    assert answer['node']['title'] == 'Read CSV'
    saved = _saved(wired)
    assert saved['nodes'][0]['params'] == {'dataset_id': 'ds2'}
    assert saved['nodes'][1] == _payload()['nodes'][1]


def test_update_refuses_a_type_change(wired):
    from ai import tools

    with pytest.raises(AIError) as refused:
        tools.tool_canvas_update_node({'name': 'demo', 'node_id': 'upload-1', 'type': 'output'}, {})
    assert refused.value.key == 'ai.toolRefused'


def test_remove_drops_every_wire_that_touched_the_node(wired):
    from ai import tools

    answer = tools.tool_canvas_remove_node({'name': 'demo', 'node_id': 'upload-1'}, {})
    assert answer['removed_connections'] == 1
    saved = _saved(wired)
    assert [node['id'] for node in saved['nodes']] == ['output-1']
    assert saved['connections'] == []


def test_the_last_node_cannot_be_removed(wired):
    from ai import tools

    tools.tool_canvas_remove_node({'name': 'demo', 'node_id': 'upload-1'}, {})
    with pytest.raises(AIError) as refused:
        tools.tool_canvas_remove_node({'name': 'demo', 'node_id': 'output-1'}, {})
    assert refused.value.key == 'ai.toolRefused'


def test_connect_is_idempotent_and_refuses_a_self_loop(wired):
    from ai import tools

    tools.tool_canvas_add_node({'name': 'demo', 'type': 'name'}, {})
    first = tools.tool_canvas_connect({'name': 'demo', 'source': 'node-0', 'target': 'output-1'}, {})
    second = tools.tool_canvas_connect({'name': 'demo', 'source': 'node-0', 'target': 'output-1'}, {})
    assert first['created'] is True
    assert second['created'] is False
    assert len(_saved(wired)['connections']) == 2
    with pytest.raises(AIError):
        tools.tool_canvas_connect({'name': 'demo', 'source': 'node-0', 'target': 'node-0'}, {})


def test_disconnect_reports_zero_for_a_wire_that_is_not_there(wired):
    from ai import tools

    assert (
        tools.tool_canvas_disconnect({'name': 'demo', 'source': 'output-1', 'target': 'upload-1'}, {})[
            'removed_connections'
        ]
        == 0
    )
    assert (
        tools.tool_canvas_disconnect({'name': 'demo', 'source': 'upload-1', 'target': 'output-1'}, {})[
            'removed_connections'
        ]
        == 1
    )
    assert _saved(wired)['connections'] == []


def test_mcp_exposes_and_runs_the_canvas_verbs(wired):
    from services import mcp

    names = {
        tool['name'] for tool in mcp.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'})['result']['tools']
    }
    assert {
        'canvas_add_node',
        'canvas_update_node',
        'canvas_remove_node',
        'canvas_connect',
        'canvas_disconnect',
    } <= names
    answer = mcp.call_tool('canvas_add_node', {'name': 'demo', 'type': 'name'})
    assert answer.get('isError') is not True
    assert json.loads(answer['content'][0]['text'])['node']['id'] == 'node-0'
