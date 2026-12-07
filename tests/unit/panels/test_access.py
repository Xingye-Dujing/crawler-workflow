"""A panel owns its tools, skills, paragraph and operations; disabling it withdraws them all."""

from __future__ import annotations

import pytest
from capabilities_kernel import operations, panel
from capabilities_kernel.operations import OperationError
from panel_host import access, catalog, layout
from runtime import paths, project_context

pytestmark = pytest.mark.unit

DEMO = panel.PanelManifest(
    id='demo',
    title_key='panel.demo.title',
    category='demo',
    placements=(panel.Placement(host='classic', region='dock', renderer='demo'),),
    permissions=('read:project', 'write:project'),
    resources=('demo.read',),
    actions=('demo.write',),
    tools=('demo_tool',),
    skills=('demo_skill',),
    context_key='panel.chat.title',
)


def _operation(identifier: str, read_only: bool, permission: str) -> operations.Operation:
    return operations.Operation(
        id=identifier,
        title=identifier,
        description=identifier,
        input_schema={'type': 'object'},
        handler=lambda args, ctx: {'ok': True},
        permissions=(permission,),
        annotations={'readOnlyHint': True} if read_only else {},
    )


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    layout.path('default').unlink(missing_ok=True)
    project_context.clear(paths.scope().data_dir)
    monkeypatch.setattr(
        catalog,
        'sources',
        lambda account='': [{'manifest': DEMO, 'owner': 'builtin', 'enabled': True, 'client': '', 'client_file': ''}],
    )
    operations.reset_for_tests()
    operations.set_access_gate(access.gate)
    operations.register(_operation('demo.read', True, 'read:project'))
    operations.register(_operation('demo.write', False, 'write:project'))
    operations.register(_operation('core.read', True, 'read:project'))
    yield
    operations.reset_for_tests()
    layout.path('default').unlink(missing_ok=True)
    project_context.clear(paths.scope().data_dir)


def test_an_enabled_panel_keeps_its_contribution_visible():
    assert 'demo' in access.enabled('default')
    assert access.disabled_tools('default') == set()
    assert access.disabled_skills('default') == set()
    assert access.context_lines('default')


def test_hiding_a_panel_withdraws_its_tools_skills_and_paragraph():
    layout.update('default', {'hidden': ['demo']})
    assert 'demo' not in access.enabled('default')
    assert access.disabled_tools('default') == {'demo_tool'}
    assert access.disabled_skills('default') == {'demo_skill'}
    assert access.context_lines('default') == []


def test_withdrawal_reads_the_three_facts_once():
    """The harness builds tools, skills and prompt together; one read keeps them consistent."""
    layout.update('default', {'hidden': ['demo']})
    off = access.withdrawal('default')
    assert off == {
        'tools': {'demo_tool'},
        'skills': {'demo_skill'},
        'paragraphs': [],
    }
    assert off['tools'] == access.disabled_tools('default')
    assert off['skills'] == access.disabled_skills('default')
    assert off['paragraphs'] == access.context_lines('default')


def test_a_context_paragraph_is_bounded(monkeypatch):
    """A panel's paragraph is a sentence of context, not a second prompt: it is cut per panel."""
    monkeypatch.setattr(access, 't', lambda key: 'x' * 9000)
    lines = access.context_lines('default')
    assert lines and len(lines[0]) == access.MAX_PARAGRAPH


def test_a_disabled_panel_refuses_its_operation_by_name():
    layout.update('default', {'hidden': ['demo']})
    with pytest.raises(OperationError) as caught:
        operations.run(operations.get('demo.write'), {}, {'account': 'default'})
    assert caught.value.code == 'panel.disabled'


def test_an_operation_no_panel_owns_stays_available():
    layout.update('default', {'hidden': ['demo']})
    assert operations.run(operations.get('core.read'), {}, {'account': 'default'}) == {'ok': True}


def test_the_gate_is_the_only_place_the_rule_lives():
    layout.update('default', {'hidden': ['demo']})
    operations.set_access_gate(None)
    assert operations.run(operations.get('demo.write'), {}, {'account': 'default'}) == {'ok': True}


def test_a_layout_change_publishes_but_a_panel_switch_does_not():
    from panel_host import events

    client = events.subscribe()
    try:
        layout.update('default', {'active': 'artifacts'})
        assert client.empty(), 'switching panels must not make every reader refetch the map'
        layout.update('default', {'hidden': ['demo']})
        assert client.get_nowait()['panel'] == ''
    finally:
        events.unsubscribe(client)
