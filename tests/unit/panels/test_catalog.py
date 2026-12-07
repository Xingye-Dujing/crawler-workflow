"""The boot map: what each host draws, what health it reports, and the revision it changes with."""

from __future__ import annotations

import json

import pytest
from panel_host import catalog, layout
from runtime import paths, project_context

pytestmark = pytest.mark.unit

ENV = {
    'kind': 'local_web',
    'capabilities': {'cmd_exec': True, 'user_files': True, 'python_exec': True, 'browser': True},
}


@pytest.fixture(autouse=True)
def clean_layout():
    layout.path('default').unlink(missing_ok=True)
    project_context.clear(paths.scope().data_dir)
    yield
    layout.path('default').unlink(missing_ok=True)
    project_context.clear(paths.scope().data_dir)


def _entry(boot, panel_id):
    return next(item for item in boot['entries'] if item['id'] == panel_id)


def test_the_island_gets_the_workspace_profile_in_order():
    boot = catalog.boot('default', 'island', ENV)
    assert boot['profile'] == 'workspace'
    assert boot['entries'][0]['id'] == 'chat'
    assert boot['entries'][-1]['id'] == 'settings'
    assert len(boot['entries']) == 13
    assert all(item['health'] == {'state': 'active'} for item in boot['entries'])


def test_the_classic_host_gets_the_dock_whatever_the_island_profile():
    layout.update('default', {'profile': 'minimal'})
    boot = catalog.boot('default', 'classic', ENV)
    assert [item['id'] for item in boot['entries']] == [
        'console',
        'runs',
        'exports',
        'datasets',
        'workflows',
        'cookies',
        'lexicon',
        'schedules',
        'processes',
        'biblio',
        'settings',
    ]


def test_a_hidden_panel_is_disabled_with_a_named_health():
    layout.update('default', {'hidden': ['plugins']})
    entry = _entry(catalog.boot('default', 'island', ENV), 'plugins')
    assert entry['enabled'] is False
    assert entry['health'] == {'state': 'disabled'}


def test_a_required_panel_survives_the_hidden_list():
    layout.update('default', {'hidden': ['chat']})
    entry = _entry(catalog.boot('default', 'island', ENV), 'chat')
    assert entry['enabled'] is True


def test_a_cloud_host_refuses_the_local_panels_by_name():
    cloud = {'kind': 'cloud', 'capabilities': {}}
    boot = catalog.boot('default', 'island', cloud)
    assert _entry(boot, 'workspace')['health'] == {'state': 'failed', 'reason': 'cloud_refused'}
    assert _entry(boot, 'python')['health'] == {'state': 'failed', 'reason': 'requires', 'detail': 'python_exec'}
    assert _entry(boot, 'chat')['enabled'] is True


def test_the_revision_is_stable_and_moves_with_the_layout():
    first = catalog.boot('default', 'island', ENV)['rev']
    assert catalog.boot('default', 'island', ENV)['rev'] == first
    layout.update('default', {'hidden': ['plugins']})
    assert catalog.boot('default', 'island', ENV)['rev'] != first


def test_the_host_filter_keeps_only_that_hosts_placements():
    boot = catalog.boot('default', 'classic', ENV)
    settings = _entry(boot, 'settings')
    assert {item['host'] for item in settings['placements']} == {'classic'}


def test_find_answers_one_panel_and_a_missing_id_is_none():
    manifest, entry = catalog.find('default', 'chat', ENV)
    assert manifest.id == 'chat' and entry['enabled'] is True
    assert catalog.find('default', 'nope', ENV) is None


def test_a_project_order_that_is_not_a_number_still_answers_the_map(tmp_path):
    """A shared project file is untrusted: its order is a hint, so an unusable value must not
    reach the sort (it used to raise there and take both hosts' boot map down)."""
    project = tmp_path / 'paper'
    (project / '.cixi').mkdir(parents=True)
    (project / '.cixi' / 'project.json').write_text('{}', encoding='utf-8')
    (project / '.cixi' / 'panels.json').write_text(
        json.dumps({'order': {'chat': 'high', 'plugins': 4}}),
        encoding='utf-8',
    )
    project_context.set_root(paths.scope().data_dir, project)
    boot = catalog.boot('default', 'island', ENV)
    assert boot['entries'], 'the map still answers with the built-in panels'
    assert next(item for item in boot['entries'] if item['id'] == 'plugins')['order'] == 4
    assert next(item for item in boot['entries'] if item['id'] == 'chat')['order'] == 0
