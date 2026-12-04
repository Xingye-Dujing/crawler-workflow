"""A project may bound what an external host can do; the owner's own shell is never bounded."""

from __future__ import annotations

import pytest
from capabilities_kernel import operations
from capabilities_kernel.operations import OperationError

from services.projects.store import Project, bind, unbind

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _product_operations():
    from surfaces import product, project, tool_operations

    tool_operations.register_tool_operations()
    project.register_project_operations()
    product.register_product_operations()
    yield
    unbind()


def _run(operation_id: str, caller: str, **args) -> dict:
    return operations.run(operations.get(operation_id), args, {'caller': caller})


def test_init_writes_the_boundary_and_policy_reads_it(tmp_path):
    project = Project(tmp_path)
    project.init('paper', allowed_groups=['dataset', 'run'])
    assert project.meta()['agents'] == {'allowed_groups': ['dataset', 'run']}
    assert project.policy()['allowed_groups'] == ('dataset', 'run')


def test_a_project_without_the_field_is_unrestricted(tmp_path):
    project = Project(tmp_path)
    project.init('paper')
    assert project.policy() == {'allowed_groups': ()}


@pytest.mark.parametrize('agents', ['not-an-object', {'allowed_groups': 'dataset'}, {'allowed_groups': [1]}])
def test_a_malformed_boundary_is_refused_by_name(tmp_path, agents):
    import json

    project = Project(tmp_path)
    project.init('paper')
    meta = project.meta()
    meta['agents'] = agents
    project.meta_path.write_text(json.dumps(meta), encoding='utf-8')
    with pytest.raises(Exception) as refused:
        project.policy()
    assert getattr(refused.value, 'code', '') == 'project.invalid'


def test_a_host_gets_the_listed_groups_and_nothing_else(tmp_path):
    Project(tmp_path).init('paper', allowed_groups=['dataset'])
    bind(tmp_path)
    assert 'datasets' in _run('dataset.list', 'mcp')
    with pytest.raises(OperationError) as refused:
        _run('workflow.list', 'mcp')
    assert refused.value.code == 'project.forbidden'
    assert 'dataset' in refused.value.message and 'workflow.list' in refused.value.message


def test_the_owner_is_never_bounded(tmp_path):
    Project(tmp_path).init('paper', allowed_groups=['dataset'])
    bind(tmp_path)
    assert 'workflows' in _run('workflow.list', 'cli')


def test_an_restricted_project_cannot_be_switched_by_a_host(tmp_path):
    Project(tmp_path).init('paper', allowed_groups=['dataset'])
    bind(tmp_path)
    for operation_id in ('project.open', 'project.init', 'project.close'):
        with pytest.raises(OperationError) as refused:
            _run(operation_id, 'mcp')
        assert refused.value.code == 'project.forbidden'
    # The owner closes it with their own hands.
    assert _run('project.close', 'cli')['ok'] is True


def test_no_project_means_no_boundary():
    assert 'workflows' in _run('workflow.list', 'mcp')


def test_the_mcp_surface_is_held_to_the_boundary(tmp_path):
    """The host reaches operations through MCP; the refusal must survive that path intact."""
    from services import mcp

    Project(tmp_path).init('paper', allowed_groups=['dataset'])
    bind(tmp_path)
    refused = mcp.call_tool('workflow_list', {})
    assert refused['isError'] is True
    assert 'outside' in refused['content'][0]['text']

    allowed = mcp.call_tool('dataset_list', {})
    assert not allowed.get('isError'), allowed


def test_the_owner_writes_reads_and_clears_the_boundary(tmp_path):
    Project(tmp_path).init('paper')
    bind(tmp_path)
    written = _run('project.policy_write', 'cli', project=str(tmp_path), allowed_groups=['dataset', 'run'])
    assert written['allowed_groups'] == ['dataset', 'run']
    assert _run('project.policy', 'cli', project=str(tmp_path))['allowed_groups'] == ['dataset', 'run']
    # Every legal group is offered, so the caller does not have to guess the vocabulary.
    assert 'workflow' in _run('project.policy', 'cli', project=str(tmp_path))['groups']

    cleared = _run('project.policy_write', 'cli', project=str(tmp_path), allowed_groups=[])
    assert cleared['allowed_groups'] == []
    assert 'agents' not in Project(tmp_path).meta()


def test_an_unknown_group_is_refused_by_name(tmp_path):
    Project(tmp_path).init('paper')
    with pytest.raises(OperationError) as refused:
        _run('project.policy_write', 'cli', project=str(tmp_path), allowed_groups=['dataset', 'datasets'])
    assert refused.value.code == 'project.groupUnknown'
    assert 'datasets' in refused.value.message and 'workflow' in refused.value.message


def test_init_validates_the_groups_it_is_given(tmp_path):
    with pytest.raises(OperationError) as refused:
        _run('project.init', 'cli', project=str(tmp_path), allowed_groups=['nonsense'])
    assert refused.value.code == 'project.groupUnknown'


def test_a_host_under_a_boundary_cannot_rewrite_it(tmp_path):
    Project(tmp_path).init('paper', allowed_groups=['dataset'])
    bind(tmp_path)
    with pytest.raises(OperationError) as refused:
        _run('project.policy_write', 'mcp', project=str(tmp_path), allowed_groups=[])
    assert refused.value.code == 'project.forbidden'
