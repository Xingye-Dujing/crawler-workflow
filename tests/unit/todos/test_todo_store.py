"""The user's own task list: ordering, dates, refusals, and its separation from the plan."""

from __future__ import annotations

import pytest

from services import todos

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean():
    import contextlib
    from pathlib import Path

    def drop():
        for suffix in ('', '-wal', '-shm'):
            with contextlib.suppress(OSError):
                Path(todos.db_path() + suffix).unlink()

    drop()
    yield
    drop()


def test_the_inbox_exists_and_a_new_item_goes_to_its_end():
    assert todos.lists()[0]['id'] == todos.INBOX
    first = todos.add('写第三章')
    second = todos.add('补图注')
    assert second['sort_order'] > first['sort_order']
    assert [row['title'] for row in todos.items()] == ['写第三章', '补图注']


def test_completing_keeps_the_row_and_reopening_clears_the_stamp():
    row = todos.add('读完论文')
    done = todos.complete(row['id'])
    assert done['status'] == 'done' and done['completed_at']
    assert len(todos.items()) == 1, 'a finished item is kept, not deleted'
    again = todos.complete(row['id'], False)
    assert again['status'] == 'open' and again['completed_at'] == ''


def test_the_explicit_order_is_what_a_drag_rewrites():
    a = todos.add('a')
    b = todos.add('b')
    c = todos.add('c')
    todos.reorder(todos.INBOX, [c['id'], a['id'], b['id']])
    assert [row['id'] for row in todos.items()] == [c['id'], a['id'], b['id']]


def test_a_due_date_is_a_local_calendar_date():
    row = todos.add('交开题', due_date='2026-12-20')
    assert row['due_date'] == '2026-12-20'
    with pytest.raises(todos.TodoError) as refused:
        todos.add('坏日期', due_date='2026-13-40')
    assert refused.value.key == 'todo.badDate'


def test_an_empty_or_oversized_title_is_refused_by_name():
    with pytest.raises(todos.TodoError) as empty:
        todos.add('   ')
    assert empty.value.key == 'todo.emptyTitle'
    with pytest.raises(todos.TodoError) as big:
        todos.add('x' * (todos.MAX_TITLE + 1))
    assert big.value.key == 'todo.titleTooLong'


def test_an_unknown_id_is_named_not_silently_ignored():
    with pytest.raises(todos.TodoError) as refused:
        todos.complete('td_missing')
    assert refused.value.key == 'todo.unknown'
    with pytest.raises(todos.TodoError) as unknown:
        todos.update('td_missing', title='x')
    assert unknown.value.key == 'todo.unknown'


def test_update_refuses_unknown_fields_and_changing_nothing():
    row = todos.add('原文')
    with pytest.raises(todos.TodoError) as field:
        todos.update(row['id'], status='done')
    assert field.value.key == 'todo.badField'
    with pytest.raises(todos.TodoError) as nothing:
        todos.update(row['id'])
    assert nothing.value.key == 'todo.nothingToChange'


def test_delete_reports_whether_it_removed_anything():
    row = todos.add('临时')
    assert todos.delete(row['id']) is True
    assert todos.delete(row['id']) is False


def test_the_plan_and_the_todo_list_are_different_stores():
    """The plan is per-turn state in the AI store (ai.db); a todo is a person's list in todos.db."""
    import sqlite3

    from runtime import paths

    assert todos.db_path() == paths.scope().todos_db
    assert not todos.db_path().endswith('ai.db')
    todos.add('我的事')
    conn = sqlite3.connect(todos.db_path())
    try:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally:
        conn.close()
    assert {'todos', 'todo_lists'} <= tables
