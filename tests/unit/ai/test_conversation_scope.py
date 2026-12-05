"""A conversation is tagged with the project it started in; the list follows the open project."""

from __future__ import annotations

import pytest
from ai_host.store import Store
from core.config import Config

pytestmark = pytest.mark.unit


@pytest.fixture()
def store(tmp_path) -> Store:
    return Store(str(tmp_path / 'ai.db'))


def test_a_new_conversation_carries_its_project_tag(store):
    tagged = store.create_conversation('default', title='in paper', project='F:/papers/one')
    plain = store.create_conversation('default', title='account-level')
    assert tagged['project'] == 'F:/papers/one'
    assert plain['project'] == ''


def test_the_list_follows_the_tag(store):
    store.create_conversation('default', title='in paper', project='F:/papers/one')
    store.create_conversation('default', title='account-level')

    assert [row['title'] for row in store.list_conversations('default', project='F:/papers/one')] == ['in paper']
    assert [row['title'] for row in store.list_conversations('default', project='')] == ['account-level']
    assert len(store.list_conversations('default')) == 2, 'no filter is the diagnostics view'


def test_a_database_from_before_the_column_still_opens(tmp_path):
    """The column is additive: an existing ai.db gains it and its rows read as account-level."""
    import sqlite3

    path = tmp_path / 'old.db'
    connection = sqlite3.connect(path)
    connection.execute(
        "CREATE TABLE conversations (id TEXT PRIMARY KEY, account TEXT NOT NULL, title TEXT DEFAULT '', "
        'created_at TEXT NOT NULL, updated_at TEXT NOT NULL, pinned INTEGER DEFAULT 0, archived INTEGER DEFAULT 0, '
        "skills TEXT NOT NULL DEFAULT '[]')"
    )
    connection.execute(
        'INSERT INTO conversations (id, account, title, created_at, updated_at) '
        "VALUES ('conv_old', 'default', 'old', '2026-01-01', '2026-01-01')"
    )
    connection.commit()
    connection.close()

    store = Store(str(path))
    assert [row['title'] for row in store.list_conversations('default', project='')] == ['old']
    assert store.list_conversations('default', project='F:/papers/one') == []


def test_continuing_another_projects_conversation_is_refused(tmp_path):
    from ai_host.harness.errors import HarnessError
    from ai_host.harness.projector import Projector

    store = Store(str(tmp_path / 'ai.db'))
    row = store.create_conversation('default', title='a', project='F:/papers/a')

    with pytest.raises(HarnessError) as refused:
        Projector(store, account='default', conversation_id=row['id'], project='F:/papers/b').start_turn('继续')
    assert refused.value.key == 'conversation.otherProject'

    # The conversation's own project, or a caller with no opinion (retry/resume), continues it.
    same = Projector(store, account='default', conversation_id=row['id'], project='F:/papers/a')
    same.start_turn('继续')
    assert same.turn_id
    resumed = Projector(store, account='default', conversation_id=row['id'])
    resumed.start_turn('再继续')
    assert resumed.turn_id


def test_the_facade_scopes_listing_and_creation_to_the_open_project(tmp_path, monkeypatch):
    from ai_host.harness.workspace import HarnessWorkspace

    from services.projects.store import Project, bind, unbind

    store = Store(str(tmp_path / 'ai.db'))
    facade = HarnessWorkspace(object(), 'default', store=store)
    store.create_conversation('default', title='account-level')

    project = Project(tmp_path / 'paper')
    project.init('paper')
    monkeypatch.setattr(Config, 'DATA_DIR', str(tmp_path / 'data'))
    bind(project.root)
    try:
        opened = facade.create_conversation('default', title='in project')
        assert opened['project'] == str(project.root)
        assert [row['title'] for row in facade.conversations('default')] == ['in project']
    finally:
        unbind()
    assert [row['title'] for row in facade.conversations('default')] == ['account-level']
