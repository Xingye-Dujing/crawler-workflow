"""The user's own task list: durable, cross-conversation, and separate from the AI's plan.

A plan is what the model is doing in THIS turn (``update_plan``, ``agent-plan.tsx``, turn events). A
todo is the person's own list: it survives the conversation, the model may only touch it when asked,
and finishing one is the user's call. They are stored apart on purpose.

``todos.db`` lives in the account tree (``runtime.paths``), so a test data root moves it with
everything else. Rows keep an explicit integer ``sort_order`` (a drag is a decision, not a
timestamp) and an ``origin`` that says whether the user, a plan step or the assistant created it.
"""

from __future__ import annotations

import contextlib
import os
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import date

from runtime import paths

STATUSES = ('open', 'done')
ORIGINS = ('user', 'plan', 'ai')
MAX_TITLE = 300
MAX_NOTES = 20_000
MAX_TAGS = 200
INBOX = 'inbox'
#: A list this long is no longer a list; the panel pages by narrowing instead.
MAX_ITEMS = 1000

_LOCK = threading.RLock()


class TodoError(ValueError):
    """A named refusal: ``key`` is the catalogue id the panel shows."""

    def __init__(self, key: str, **params):
        self.key = str(key)
        self.params = dict(params)
        super().__init__(self.key)


def db_path() -> str:
    """Resolved at call time: the scope (account, open project) may change between calls."""
    return paths.scope().todos_db


def _now() -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime())


@contextlib.contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    target = db_path()
    os.makedirs(os.path.dirname(target) or '.', exist_ok=True)
    with _LOCK:
        conn = sqlite3.connect(target, timeout=10)
        try:
            conn.row_factory = sqlite3.Row
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute('PRAGMA synchronous=NORMAL')
            _ensure(conn)
            yield conn
            conn.commit()
        finally:
            conn.close()


def _ensure(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS todo_lists (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS todos (
            id TEXT PRIMARY KEY,
            list_id TEXT NOT NULL DEFAULT 'inbox',
            title TEXT NOT NULL,
            notes_md TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'open',
            priority INTEGER NOT NULL DEFAULT 0,
            due_date TEXT NOT NULL DEFAULT '',
            tags TEXT NOT NULL DEFAULT '',
            sort_order INTEGER NOT NULL DEFAULT 0,
            origin TEXT NOT NULL DEFAULT 'user',
            conversation_id TEXT NOT NULL DEFAULT '',
            turn_id TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            completed_at TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS todos_by_list ON todos(list_id, status, sort_order);
        """
    )
    conn.execute(
        'INSERT INTO todo_lists (id, name, sort_order, created_at) VALUES (?,?,?,?) ON CONFLICT(id) DO NOTHING',
        (INBOX, 'Inbox', 0, _now()),
    )


def _row(row: sqlite3.Row) -> dict:
    return dict(row)


def _clean_date(value: str) -> str:
    text = str(value or '').strip()
    if not text:
        return ''
    try:
        date.fromisoformat(text)
    except ValueError as exc:
        raise TodoError('todo.badDate', value=text) from exc
    return text


def _clean_title(value: str) -> str:
    text = str(value or '').strip()
    if not text:
        raise TodoError('todo.emptyTitle')
    if len(text) > MAX_TITLE:
        raise TodoError('todo.titleTooLong', limit=MAX_TITLE)
    return text


def _clean_notes(value: str) -> str:
    text = str(value or '')
    if len(text) > MAX_NOTES:
        raise TodoError('todo.notesTooLong', limit=MAX_NOTES)
    return text


def _clean_priority(value) -> int:
    try:
        number = int(value or 0)
    except (TypeError, ValueError) as exc:
        raise TodoError('todo.badPriority') from exc
    if not 0 <= number <= 3:
        raise TodoError('todo.badPriority')
    return number


def _clean_origin(value: str) -> str:
    text = str(value or 'user')
    if text not in ORIGINS:
        raise TodoError('todo.badOrigin', value=text)
    return text


def _one(conn: sqlite3.Connection, todo_id: str) -> dict:
    row = conn.execute('SELECT * FROM todos WHERE id=?', (str(todo_id or ''),)).fetchone()
    if row is None:
        raise TodoError('todo.unknown', id=str(todo_id or ''))
    return _row(row)


def lists() -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            'SELECT l.*, '
            "(SELECT COUNT(*) FROM todos t WHERE t.list_id=l.id AND t.status='open') AS open_count "
            'FROM todo_lists l ORDER BY l.sort_order, l.id',
        ).fetchall()
    return [_row(row) for row in rows]


def items(list_id: str = '', status: str = '', limit: int = 200) -> list[dict]:
    with _connect() as conn:
        sql = 'SELECT * FROM todos WHERE 1=1'
        args: list = []
        if str(list_id or '').strip():
            sql += ' AND list_id=?'
            args.append(str(list_id).strip())
        wanted = str(status or '').strip()
        if wanted:
            if wanted not in STATUSES:
                raise TodoError('todo.badStatus', value=wanted)
            sql += ' AND status=?'
            args.append(wanted)
        sql += ' ORDER BY status, sort_order, created_at LIMIT ?'
        args.append(max(1, min(int(limit or 200), MAX_ITEMS)))
        rows = conn.execute(sql, args).fetchall()
    return [_row(row) for row in rows]


def add(
    title: str,
    *,
    notes_md: str = '',
    list_id: str = INBOX,
    due_date: str = '',
    priority=0,
    tags: str = '',
    origin: str = 'user',
    conversation_id: str = '',
    turn_id: str = '',
) -> dict:
    target = str(list_id or INBOX).strip()
    clean_title = _clean_title(title)
    row_id = 'td_' + uuid.uuid4().hex[:16]
    now = _now()
    with _connect() as conn:
        if conn.execute('SELECT 1 FROM todo_lists WHERE id=?', (target,)).fetchone() is None:
            raise TodoError('todo.unknownList', id=target)
        count = conn.execute('SELECT COUNT(*) FROM todos WHERE list_id=?', (target,)).fetchone()[0]
        if int(count) >= MAX_ITEMS:
            raise TodoError('todo.full', limit=MAX_ITEMS)
        top = conn.execute('SELECT COALESCE(MAX(sort_order), 0) FROM todos WHERE list_id=?', (target,)).fetchone()[0]
        conn.execute(
            'INSERT INTO todos (id, list_id, title, notes_md, status, priority, due_date, tags, sort_order, '
            'origin, conversation_id, turn_id, created_at, updated_at) '
            'VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (
                row_id,
                target,
                clean_title,
                _clean_notes(notes_md),
                'open',
                _clean_priority(priority),
                _clean_date(due_date),
                str(tags or '')[:MAX_TAGS],
                int(top) + 10,
                _clean_origin(origin),
                str(conversation_id or '')[:120],
                str(turn_id or '')[:120],
                now,
                now,
            ),
        )
        return _one(conn, row_id)


def update(todo_id: str, **fields) -> dict:
    allowed = {'title', 'notes_md', 'list_id', 'due_date', 'priority', 'tags'}
    unknown = set(fields) - allowed
    if unknown:
        raise TodoError('todo.badField', name=sorted(unknown)[0])
    changes: dict = {}
    for key, value in fields.items():
        if key == 'title':
            changes[key] = _clean_title(value)
        elif key == 'notes_md':
            changes[key] = _clean_notes(value)
        elif key == 'due_date':
            changes[key] = _clean_date(value)
        elif key == 'priority':
            changes[key] = _clean_priority(value)
        elif key == 'tags':
            changes[key] = str(value or '')[:MAX_TAGS]
        elif key == 'list_id':
            changes[key] = str(value or INBOX).strip()
    if not changes:
        raise TodoError('todo.nothingToChange')
    with _connect() as conn:
        current = _one(conn, todo_id)
        if 'list_id' in changes and changes['list_id'] != current['list_id']:
            if conn.execute('SELECT 1 FROM todo_lists WHERE id=?', (changes['list_id'],)).fetchone() is None:
                raise TodoError('todo.unknownList', id=changes['list_id'])
            top = conn.execute(
                'SELECT COALESCE(MAX(sort_order), 0) FROM todos WHERE list_id=?',
                (changes['list_id'],),
            ).fetchone()[0]
            changes['sort_order'] = int(top) + 10
        assignments = ', '.join(f'{name}=?' for name in changes)
        conn.execute(
            f'UPDATE todos SET {assignments}, updated_at=? WHERE id=?',
            (*changes.values(), _now(), current['id']),
        )
        return _one(conn, current['id'])


def complete(todo_id: str, done: bool = True) -> dict:
    status = 'done' if done else 'open'
    now = _now()
    with _connect() as conn:
        _one(conn, todo_id)
        conn.execute(
            'UPDATE todos SET status=?, completed_at=?, updated_at=? WHERE id=?',
            (status, now if done else '', now, str(todo_id)),
        )
        return _one(conn, todo_id)


def delete(todo_id: str) -> bool:
    with _connect() as conn:
        cursor = conn.execute('DELETE FROM todos WHERE id=?', (str(todo_id or ''),))
        return cursor.rowcount > 0


def reorder(list_id: str, ids: list[str]) -> list[dict]:
    """Rewrite one list's order from the ids the user dropped, in their new sequence."""
    target = str(list_id or INBOX).strip()
    sequence = [str(item) for item in ids or []]
    if len(set(sequence)) != len(sequence):
        raise TodoError('todo.duplicateOrder')
    with _connect() as conn:
        known = {row[0] for row in conn.execute('SELECT id FROM todos WHERE list_id=?', (target,)).fetchall()}
        unknown = [item for item in sequence if item not in known]
        if unknown:
            raise TodoError('todo.unknown', id=unknown[0])
        for position, item in enumerate(sequence, 1):
            conn.execute(
                'UPDATE todos SET sort_order=?, updated_at=? WHERE id=? AND list_id=?',
                (position * 10, _now(), item, target),
            )
    return items(list_id=target)


def create_list(name: str) -> dict:
    text = str(name or '').strip()
    if not text:
        raise TodoError('todo.emptyListName')
    row_id = 'tl_' + uuid.uuid4().hex[:12]
    with _connect() as conn:
        top = conn.execute('SELECT COALESCE(MAX(sort_order), 0) FROM todo_lists').fetchone()[0]
        conn.execute(
            'INSERT INTO todo_lists (id, name, sort_order, created_at) VALUES (?,?,?,?)',
            (row_id, text[:60], int(top) + 10, _now()),
        )
        return _row(conn.execute('SELECT * FROM todo_lists WHERE id=?', (row_id,)).fetchone())
