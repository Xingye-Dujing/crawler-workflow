"""The user's knowledge base: collections of notes, searchable, kept beside the project.

Not the same thing as three neighbours it is often confused with:

* the capability catalogue (``ai.capability_docs``) is the product's own documentation;
* a *memory* (``ai_host.store.memory``) is a short fact injected into every later turn;
* a conversation attachment is a file one chat uploaded.

An entry here is the person's own note, excerpt or annotation. It is account-level (``knowledge.db``
in ``runtime.paths``) and carries a ``project`` TAG rather than living inside the project directory,
because a note is reused across papers while a project folder is meant to be shared. A source file
is linked by (kind, id) and never copied.

Search is FTS5. It is part of CPython's bundled SQLite on all three platforms, but a distro may build
without it, so the store refuses by name (``knowledge.ftsMissing``) instead of silently degrading to
a substring match that ranks differently.
"""

from __future__ import annotations

import contextlib
import os
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator

from runtime import paths

#: Chinese has no spaces: index and query both use CJK unigrams + bigrams so any 2+ character
#: phrase finds its text (the same idea as ``ai.context.docs_search``, but inside FTS5).
_RUNS = re.compile(r'[\u3400-\u9fff]+|[A-Za-z0-9_]+')

MAX_TITLE = 300
MAX_BODY = 200_000
MAX_ENTRIES = 5_000
MAX_RESULTS = 100
INBOX = 'inbox'

_LOCK = threading.RLock()


class KnowledgeError(ValueError):
    """A named refusal: ``key`` is the catalogue id the panel and tools show."""

    def __init__(self, key: str, **params):
        self.key = str(key)
        self.params = dict(params)
        super().__init__(self.key)


def db_path() -> str:
    return paths.scope().knowledge_db


def _now() -> str:
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime())


def project_tag() -> str:
    """The open project's folder name, or '' outside a project (the entry is account-wide)."""
    from services.projects.store import active_project

    project = active_project()
    if project is None:
        return ''
    return os.path.basename(str(project.root).rstrip('\\/'))[:120]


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
        CREATE TABLE IF NOT EXISTS collections (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            parent_id TEXT NOT NULL DEFAULT '',
            sort_order INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS entries (
            id TEXT PRIMARY KEY,
            collection_id TEXT NOT NULL DEFAULT 'inbox',
            title TEXT NOT NULL,
            body_md TEXT NOT NULL DEFAULT '',
            tags TEXT NOT NULL DEFAULT '',
            project TEXT NOT NULL DEFAULT '',
            source_kind TEXT NOT NULL DEFAULT '',
            source_id TEXT NOT NULL DEFAULT '',
            rev INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS links (
            entry_id TEXT NOT NULL,
            kind TEXT NOT NULL,
            ref_id TEXT NOT NULL,
            label TEXT NOT NULL DEFAULT '',
            PRIMARY KEY (entry_id, kind, ref_id)
        );
        CREATE TABLE IF NOT EXISTS attachments (
            entry_id TEXT NOT NULL,
            source_kind TEXT NOT NULL,
            source_id TEXT NOT NULL,
            name TEXT NOT NULL DEFAULT '',
            size INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS entries_by_collection ON entries(collection_id, updated_at);
        """
    )
    try:
        conn.executescript(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
                title, body_md, source_id UNINDEXED
            );
            """
        )
    except sqlite3.OperationalError as exc:
        raise KnowledgeError('knowledge.ftsMissing', detail=str(exc)[:120]) from exc
    conn.execute(
        'INSERT INTO collections (id, name, sort_order, created_at) VALUES (?,?,?,?) ON CONFLICT(id) DO NOTHING',
        (INBOX, 'Inbox', 0, _now()),
    )


def _row(row: sqlite3.Row) -> dict:
    return dict(row)


def _entry(conn: sqlite3.Connection, entry_id: str) -> dict:
    row = conn.execute('SELECT * FROM entries WHERE id=?', (str(entry_id or ''),)).fetchone()
    if row is None:
        raise KnowledgeError('knowledge.unknown', id=str(entry_id or ''))
    data = _row(row)
    data['links'] = [
        _row(item)
        for item in conn.execute(
            'SELECT kind, ref_id, label FROM links WHERE entry_id=? ORDER BY kind, ref_id', (data['id'],)
        ).fetchall()
    ]
    data['attachments'] = [
        _row(item)
        for item in conn.execute(
            'SELECT source_kind, source_id, name, size FROM attachments WHERE entry_id=?', (data['id'],)
        ).fetchall()
    ]
    return data


def collections() -> list[dict]:
    with _connect() as conn:
        rows = conn.execute(
            'SELECT c.*, (SELECT COUNT(*) FROM entries e WHERE e.collection_id=c.id) AS entry_count '
            'FROM collections c ORDER BY c.sort_order, c.id',
        ).fetchall()
    return [_row(row) for row in rows]


def create_collection(name: str, parent_id: str = '') -> dict:
    text = str(name or '').strip()
    if not text:
        raise KnowledgeError('knowledge.emptyCollection')
    row_id = 'kc_' + uuid.uuid4().hex[:12]
    with _connect() as conn:
        top = conn.execute('SELECT COALESCE(MAX(sort_order), 0) FROM collections').fetchone()[0]
        conn.execute(
            'INSERT INTO collections (id, name, parent_id, sort_order, created_at) VALUES (?,?,?,?,?)',
            (row_id, text[:80], str(parent_id or '')[:64], int(top) + 10, _now()),
        )
        return _row(conn.execute('SELECT * FROM collections WHERE id=?', (row_id,)).fetchone())


def _tokens(text: str) -> list[str]:
    """CJK runs as unigrams and bigrams, Latin/digit runs lowercased as words."""
    out: list[str] = []
    for run in _RUNS.findall(str(text or '')):
        if run[0] >= '\u3400' and run[0] <= '\u9fff':
            out.extend(run)
            out.extend(run[index : index + 2] for index in range(len(run) - 1))
        else:
            out.append(run.lower())
    return out


def _index_text(text: str) -> str:
    return ' '.join(dict.fromkeys(_tokens(text)))


def _match(text: str) -> str:
    """A user's words as an FTS5 AND query of quoted tokens (no syntax errors, no injection).

    Chinese has no spaces, and FTS5's default tokenizer treats a whole Chinese run as one token,
    so both the index and the query are written as CJK unigrams + bigrams (the same idea
    ``ai.context.docs_search`` uses). Quoting makes ``AND``/``NEAR``/``*``/``:`` ordinary text.
    """
    tokens = _tokens(text)
    if not tokens:
        raise KnowledgeError('knowledge.emptyQuery')
    unique = list(dict.fromkeys(tokens))[:32]
    return ' '.join('"' + token + '"' for token in unique)


def _snippet(body: str, query: str, width: int = 100) -> str:
    """A window of the ORIGINAL text around the first query word, with the hit bracketed."""
    text = str(body or '')
    lowered = text.lower()
    for token in [part for part in str(query or '').split() if len(part) >= 2]:
        at = lowered.find(token.lower())
        if at >= 0:
            start = max(0, at - width // 2)
            end = min(len(text), at + len(token) + width // 2)
            return (
                ('…' if start else '')
                + text[start:at]
                + '['
                + text[at : at + len(token)]
                + ']'
                + text[at + len(token) : end]
                + ('…' if end < len(text) else '')
            )
    return text[:width] + ('…' if len(text) > width else '')


def _index(conn: sqlite3.Connection, rowid: int, entry_id: str, title: str, body: str) -> None:
    """Rewrite one entry's FTS row (no triggers: segmentation is Python, not SQL)."""
    conn.execute('DELETE FROM entries_fts WHERE rowid=?', (int(rowid),))
    conn.execute(
        'INSERT INTO entries_fts (rowid, title, body_md, source_id) VALUES (?,?,?,?)',
        (int(rowid), _index_text(title), _index_text(body), str(entry_id)),
    )


def search(query: str, collection_id: str = '', project: str = '', limit: int = 20) -> list[dict]:
    match = _match(query)
    sql = (
        'SELECT e.id, e.title, e.collection_id, e.tags, e.project, e.updated_at, e.body_md, '
        'bm25(entries_fts) AS score '
        'FROM entries_fts JOIN entries e ON e.rowid = entries_fts.rowid WHERE entries_fts MATCH ?'
    )
    args: list = [match]
    if str(collection_id or '').strip():
        sql += ' AND e.collection_id=?'
        args.append(str(collection_id).strip())
    if str(project or '').strip():
        sql += ' AND e.project=?'
        args.append(str(project).strip())
    sql += ' ORDER BY score LIMIT ?'
    args.append(max(1, min(int(limit or 20), MAX_RESULTS)))
    with _connect() as conn:
        rows = [_row(row) for row in conn.execute(sql, args).fetchall()]
    for row in rows:
        row['snippet'] = _snippet(row.pop('body_md', ''), str(query or ''))
    return rows


def read(entry_id: str) -> dict:
    with _connect() as conn:
        return _entry(conn, entry_id)


def write(
    *,
    entry_id: str = '',
    title: str,
    body_md: str = '',
    collection_id: str = INBOX,
    tags: str = '',
    project: str = '',
    source_kind: str = '',
    source_id: str = '',
    links: list[dict] | None = None,
) -> dict:
    clean_title = str(title or '').strip()
    if not clean_title:
        raise KnowledgeError('knowledge.emptyTitle')
    if len(clean_title) > MAX_TITLE:
        raise KnowledgeError('knowledge.titleTooLong', limit=MAX_TITLE)
    body = str(body_md or '')
    if len(body) > MAX_BODY:
        raise KnowledgeError('knowledge.bodyTooLong', limit=MAX_BODY)
    target = str(collection_id or INBOX)
    now = _now()
    with _connect() as conn:
        if conn.execute('SELECT 1 FROM collections WHERE id=?', (target,)).fetchone() is None:
            raise KnowledgeError('knowledge.unknownCollection', id=target)
        if entry_id:
            current = _entry(conn, entry_id)
            conn.execute(
                'UPDATE entries SET title=?, body_md=?, collection_id=?, tags=?, project=?, '
                'source_kind=?, source_id=?, rev=rev+1, updated_at=? WHERE id=?',
                (
                    clean_title,
                    body,
                    target,
                    str(tags or ''),
                    str(project or ''),
                    source_kind,
                    source_id,
                    now,
                    current['id'],
                ),
            )
            key = current['id']
            rowid = conn.execute('SELECT rowid FROM entries WHERE id=?', (key,)).fetchone()[0]
        else:
            count = conn.execute('SELECT COUNT(*) FROM entries').fetchone()[0]
            if int(count) >= MAX_ENTRIES:
                raise KnowledgeError('knowledge.full', limit=MAX_ENTRIES)
            key = 'kn_' + uuid.uuid4().hex[:16]
            cursor = conn.execute(
                'INSERT INTO entries (id, collection_id, title, body_md, tags, project, source_kind, '
                'source_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                (key, target, clean_title, body, str(tags or ''), str(project or ''), source_kind, source_id, now, now),
            )
            rowid = cursor.lastrowid
        _index(conn, int(rowid), key, clean_title, body)
        for link in links or ():
            kind = str(link.get('kind') or '').strip()
            ref_id = str(link.get('ref_id') or '').strip()
            if not kind or not ref_id:
                continue
            conn.execute(
                'INSERT INTO links (entry_id, kind, ref_id, label) VALUES (?,?,?,?) '
                'ON CONFLICT(entry_id, kind, ref_id) DO UPDATE SET label=excluded.label',
                (key, kind, ref_id, str(link.get('label') or '')),
            )
        return _entry(conn, key)


def attach(entry_id: str, source_kind: str, source_id: str, name: str = '', size: int = 0) -> None:
    with _connect() as conn:
        _entry(conn, entry_id)
        conn.execute(
            'INSERT INTO attachments (entry_id, source_kind, source_id, name, size, created_at) VALUES (?,?,?,?,?,?)',
            (entry_id, source_kind, source_id, name, int(size or 0), _now()),
        )


def delete(entry_id: str) -> bool:
    with _connect() as conn:
        found = conn.execute('SELECT rowid FROM entries WHERE id=?', (str(entry_id or ''),)).fetchone()
        if found is None:
            return False
        conn.execute('DELETE FROM entries WHERE id=?', (str(entry_id or ''),))
        conn.execute('DELETE FROM entries_fts WHERE rowid=?', (int(found[0]),))
        conn.execute('DELETE FROM links WHERE entry_id=?', (str(entry_id or ''),))
        conn.execute('DELETE FROM attachments WHERE entry_id=?', (str(entry_id or ''),))
        return True


def listing(collection_id: str = '', project: str = '', limit: int = 50) -> list[dict]:
    """Recent entries without their bodies, for the panel's middle column."""
    sql = 'SELECT id, title, collection_id, tags, project, updated_at FROM entries WHERE 1=1'
    args: list = []
    if str(collection_id or '').strip():
        sql += ' AND collection_id=?'
        args.append(str(collection_id).strip())
    if str(project or '').strip():
        sql += ' AND project=?'
        args.append(str(project).strip())
    sql += ' ORDER BY updated_at DESC LIMIT ?'
    args.append(max(1, min(int(limit or 50), MAX_RESULTS)))
    with _connect() as conn:
        return [_row(row) for row in conn.execute(sql, args).fetchall()]
