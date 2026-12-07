"""The account layout: defaults, validation, and the project's read-only patch."""

from __future__ import annotations

import json

import pytest
from panel_host import layout
from runtime import paths, project_context

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_layout():
    target = layout.path('default')
    target.unlink(missing_ok=True)
    project_context.clear(paths.scope().data_dir)
    yield
    target.unlink(missing_ok=True)
    project_context.clear(paths.scope().data_dir)


def test_the_default_is_the_workspace_profile_with_chat_active():
    rows = layout.read('default')
    assert rows['profile'] == 'workspace'
    assert rows['active'] == 'chat'
    assert rows['hidden'] == []


def test_update_persists_hidden_order_and_state():
    layout.update('default', {'hidden': ['plugins'], 'order': {'chat': 5}, 'active': 'artifacts'})
    rows = layout.read('default')
    assert rows['hidden'] == ['plugins']
    assert rows['order']['chat'] == 5
    assert rows['active'] == 'artifacts'


def test_an_unknown_profile_is_named():
    with pytest.raises(ValueError, match='panel profile'):
        layout.update('default', {'profile': 'nope'})


def test_an_unknown_field_is_named():
    with pytest.raises(ValueError, match='unknown panel layout field'):
        layout.update('default', {'colour': 'red'})


def test_a_corrupt_file_is_named_not_treated_as_empty():
    layout.path('default').write_text('{', encoding='utf-8')
    with pytest.raises(ValueError, match='panel layout'):
        layout.read('default')
    row = layout.effective('default')
    assert row['error']


def test_effective_applies_hidden_and_account_order():
    layout.update('default', {'hidden': ['plugins'], 'order': {'chat': 7}})
    row = layout.effective('default')
    assert 'plugins' not in row['visible']
    assert row['order']['chat'] == 7


def test_a_project_can_require_a_panel_and_the_account_order_wins(tmp_path):
    project = tmp_path / 'paper'
    (project / '.cixi').mkdir(parents=True)
    (project / '.cixi' / 'project.json').write_text('{}', encoding='utf-8')
    (project / '.cixi' / 'panels.json').write_text(
        json.dumps({'require': ['plugins'], 'order': {'chat': 3}}),
        encoding='utf-8',
    )
    project_context.set_root(paths.scope().data_dir, project)
    layout.update('default', {'profile': 'focus', 'order': {'chat': 9}})
    row = layout.effective('default')
    assert 'plugins' in row['visible']
    assert row['order']['chat'] == 9
