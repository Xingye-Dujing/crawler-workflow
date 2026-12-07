"""The assistant's toolset is the product's plus the operations marked internal — one vocabulary."""

from __future__ import annotations

import pytest
from core.config import Config

pytestmark = pytest.mark.unit


def _specs() -> dict:
    from surfaces.agent import internal_tools

    return internal_tools()


def test_the_assistant_gets_every_product_tool_and_the_internal_operations():
    from ai.tools import TOOLS
    from capabilities_kernel import operations
    from surfaces import register_all

    register_all()
    specs = _specs()
    assert set(TOOLS) <= set(specs), 'a product tool must reach the assistant'
    assert {'project_status', 'project_policy', 'operation_audit', 'panel_list', 'panel_dump'} <= set(specs)
    internal = {
        operation.id.replace('.', '_') for operation in operations.all_operations() if 'internal' in operation.surface
    }
    # Exactly the internal operations that are not already product tools, each once: a capability
    # offered twice would be a second description.
    assert set(specs) - set(TOOLS) == internal - set(TOOLS)


def test_an_internal_operation_reads_through_the_shared_dispatcher(tmp_path, monkeypatch):
    from services import audit

    monkeypatch.setattr(Config, 'DATA_DIR', str(tmp_path / 'data'))
    audit.record('project.workflow_write', caller='mcp', args_summary='name=demo')

    specs = _specs()
    found = specs['operation_audit'].handler({'limit': 5}, {})
    assert found['count'] == 1
    assert found['entries'][0]['operation'] == 'project.workflow_write'

    inactive = specs['project_status'].handler({}, {})
    assert inactive['active'] is False


def test_project_status_names_the_open_project_and_its_boundary(tmp_path):
    from services.projects.store import Project, bind, unbind

    specs = _specs()
    Project(tmp_path).init('paper', allowed_groups=['dataset'])
    bind(tmp_path)
    try:
        got = specs['project_status'].handler({}, {})
        assert got['active'] is True and got['name'] == 'paper' and got['workflows'] == 0
        # The boundary is the policy read's answer; its vocabulary is the gate's own registry.
        policy = specs['project_policy'].handler({}, {})
        assert policy['allowed_groups'] == ['dataset']
        assert 'workflow' in policy['groups']
    finally:
        unbind()
