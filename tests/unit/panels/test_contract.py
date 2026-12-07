"""The panel contract refuses a declaration a host could not draw honestly."""

from __future__ import annotations

import pytest
from capabilities_kernel import panel

pytestmark = pytest.mark.unit


def _manifest(**kwargs):
    fields = {
        'id': 'demo',
        'title_key': 'panel.demo.title',
        'category': 'demo',
        'placements': (panel.Placement(host='island', region='main', renderer='demo'),),
    }
    fields.update(kwargs)
    return panel.PanelManifest(**fields)


def test_every_builtin_panel_is_complete():
    manifests = panel.manifests()
    assert len(manifests) == 23
    assert [manifest.id for manifest in manifests if manifest.problems()] == []
    assert [manifest.id for manifest in manifests] == sorted(manifest.id for manifest in manifests)


def test_each_declaration_lives_in_the_directory_that_names_it():
    assert set(panel.describe()) == {manifest.id for manifest in panel.manifests()}


def test_every_profile_names_a_declared_panel():
    """A profile is a set of ids, not a second catalogue: a typo would silently drop a panel."""
    from panel_host import profiles

    declared = {manifest.id for manifest in panel.manifests()}
    for name, ids in profiles.PROFILES.items():
        assert set(ids) <= declared, f'profile {name} names unknown panels: {sorted(set(ids) - declared)}'


def test_an_operation_that_is_both_a_resource_and_an_action_is_refused():
    problems = _manifest(
        resources=('demo.read',),
        actions=('demo.read',),
    ).problems()
    assert any('both a resource and an action' in problem for problem in problems)


def test_a_host_gets_only_the_regions_it_can_draw():
    problems = _manifest(placements=(panel.Placement(host='island', region='dock'),)).problems()
    assert any('dock' in problem for problem in problems)


def test_a_host_is_placed_once():
    problems = _manifest(
        placements=(
            panel.Placement(host='island', region='main'),
            panel.Placement(host='island', region='side'),
        ),
    ).problems()
    assert any('placed twice' in problem for problem in problems)


def test_only_the_conversation_and_settings_may_be_required():
    problems = _manifest(placements=(panel.Placement(host='island', region='main', required=True),)).problems()
    assert any('required' in problem for problem in problems)


def test_a_schema_column_list_is_a_list_of_names():
    """The renderer maps over `columns`; a string would draw characters and a number would throw."""
    problems = _manifest(
        placements=(panel.Placement(host='island', region='main', renderer='schema'),),
        schema={'view': 'list', 'columns': 'title'},
    ).problems()
    assert any('schema.columns' in problem for problem in problems)


def test_a_schema_that_is_not_an_object_is_refused():
    problems = _manifest(
        placements=(panel.Placement(host='island', region='main', renderer='schema'),),
        schema=['list'],
    ).problems()
    assert any('schema must be an object' in problem for problem in problems)


def test_a_schema_renderer_needs_a_known_view():
    problems = _manifest(
        placements=(panel.Placement(host='island', region='main', renderer='schema'),),
    ).problems()
    assert any('schema' in problem for problem in problems)
    problems = _manifest(
        placements=(panel.Placement(host='island', region='main', renderer='schema'),),
        schema={'view': 'kanban'},
    ).problems()
    assert any('kanban' in problem for problem in problems)


def test_settings_is_placed_in_both_hosts():
    settings = panel.get('settings')
    assert settings is not None
    assert {placement.host for placement in settings.placements} == {'island', 'classic'}
    assert settings.placement('island').required is True


def test_the_public_row_carries_no_health():
    row = panel.get('chat').public()
    assert row['id'] == 'chat'
    assert 'health' not in row
    assert row['placements'][0]['region'] == 'main'
