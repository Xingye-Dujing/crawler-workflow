"""Conversations, messages, turns, the durable event log, pending calls, commands and the inbox.

The transcript is append-only and its ORDER is the product: a message's ``seq`` is MAX+1 (never
COUNT), a turn's events are one monotonic log a reattach replays from ``after=last_seq``, and an
interrupt (``pending_calls``) or a queued message (``turn_inbox``) is taken exactly once under one
lock — answering twice must not execute an approved tool twice.
"""

from __future__ import annotations

import html
import json

from ai.ui_blocks import render_html

from ._compat import TURN, new_id, utc_now
from .base import row_dict

#: Speaker labels the exported page prints; an unknown role prints itself.
_SPEAKERS = {'user': 'You', 'assistant': 'Assistant'}

_EXPORT_CSS = """
:root { color-scheme: light dark; }
body { margin: 0 auto; max-width: 46rem; padding: 2.5rem 1.25rem 4rem;
  font: 16px/1.65 ui-sans-serif, system-ui, "Segoe UI", "Noto Sans SC", sans-serif; }
h1 { font-size: 1.5rem; line-height: 1.3; margin: 0 0 .35rem; }
.meta { color: #6b7280; font-size: .8125rem; margin-bottom: 2rem; }
.turn { border-top: 1px solid #d1d5db; padding-top: 1rem; margin-top: 1.5rem; }
.turn:first-of-type { border-top: 0; }
.who { font-size: .8125rem; font-weight: 600; letter-spacing: .02em; text-transform: uppercase; }
.when { color: #6b7280; font-size: .75rem; margin-left: .5rem; }
.body p { margin: .5rem 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.note { color: #6b7280; font-size: .8125rem; font-style: italic; }
.blk-stack { display: flex; flex-direction: column; gap: .6rem; }
.blk-row { display: flex; flex-wrap: wrap; gap: .6rem; }
.blk-row > * { flex: 1 1 12rem; min-width: 0; }
.blk-card { border: 1px solid #d1d5db; border-radius: .55rem; padding: .65rem .8rem;
  display: flex; flex-direction: column; gap: .45rem; }
.blk-title { font-size: .875rem; font-weight: 600; margin: 0; }
.blk-text { margin: 0; }
.blk-divider { border: 0; border-top: 1px solid #d1d5db; margin: .25rem 0; }
.blk-callout { border-inline-start: 3px solid var(--tone, #9ca3af); padding-inline-start: .65rem;
  display: flex; flex-direction: column; gap: .25rem; }
.blk-badge { display: inline-block; border: 1px solid var(--tone, #9ca3af); border-radius: 999px;
  color: var(--tone, inherit); padding: .05rem .5rem; font-size: .75rem; }
.blk-stat { display: flex; flex-direction: column; gap: .1rem; }
.blk-stat .blk-value { color: var(--tone, inherit); font-size: 1.1rem; font-weight: 600; }
.blk-label, .blk-delta { color: #6b7280; font-size: .78rem; }
.blk-kv { display: grid; grid-template-columns: max-content 1fr; gap: .15rem .75rem; margin: 0; }
.blk-kv dt { color: #6b7280; }
.blk-kv dd { margin: 0; }
.blk-table-wrap { overflow-x: auto; }
.blk-table { width: 100%; border-collapse: collapse; font-size: .8125rem; }
.blk-table th, .blk-table td { border-bottom: 1px solid #e5e7eb; padding: .25rem .45rem;
  text-align: start; vertical-align: top; }
.blk-table th { font-weight: 600; }
.blk-progress { display: flex; flex-direction: column; gap: .25rem; }
.blk-progress progress { width: 100%; accent-color: #6b7280; }
.blk-tone-info { --tone: #2563eb; }
.blk-tone-success { --tone: #059669; }
.blk-tone-warning { --tone: #d97706; }
.blk-tone-error { --tone: #dc2626; }
@media (prefers-color-scheme: dark) {
  body { background: #16181d; color: #e5e7eb; }
  .meta, .when, .note, .blk-label, .blk-delta, .blk-kv dt { color: #9ca3af; }
  .turn, .blk-card { border-color: #303640; }
  .blk-divider { border-top-color: #303640; }
  .blk-table th, .blk-table td { border-color: #303640; }
}
""".strip()


def _html_text(text) -> str:
    """Escape one text block and keep its own line breaks, which are part of what the model wrote."""
    return html.escape(str(text or '')).replace('\n', '<br>')


def _ui_block_node(block: dict):
    """The ``ui_block`` tree a stored ``present_artifact`` call proposed, or ``None``.

    The transcript stores the call's proposal, not the artifact row: the durable object lives in
    ``artifacts`` and carries the same payload the panel drew while the turn ran.
    """
    if str(block.get('type') or '') != 'tool_use' or str(block.get('name') or '') != 'present_artifact':
        return None
    call = block.get('input') if isinstance(block.get('input'), dict) else {}
    if str(call.get('kind') or '') != 'ui_block':
        return None
    payload = call.get('payload') if isinstance(call.get('payload'), dict) else {}
    return payload.get('block') if isinstance(payload.get('block'), dict) else None


def _html_export(conv: dict, messages: list[dict]) -> str:
    """One self-contained page: no script, no request, no asset.

    It is what the reader keeps after the conversation is deleted or the workspace moves, so it
    carries the text verbatim, draws a ``ui_block`` tree as the table or card it was, and names
    every other non-text block by kind rather than pretending to act on it.
    """
    title = str(conv.get('title') or 'Conversation')
    from i18n import get_lang, t

    lang = 'en' if get_lang() == 'en' else 'zh'
    sections = []
    for message in messages:
        role = str(message.get('role') or '')
        speaker = _SPEAKERS.get(role, role or 'Message')
        body = []
        for block in message.get('blocks') or ():
            kind = str(block.get('type') or '')
            name = str(block.get('name') or '')
            node = _ui_block_node(block)
            drawn = render_html(node) if node is not None else ''
            if kind == 'text':
                body.append(f'<p>{_html_text(block.get("text"))}</p>')
            elif drawn:
                body.append(drawn)
            elif kind:
                body.append(f'<p class="note">{html.escape(f"{kind} · {name}" if name else kind)}</p>')
        when = html.escape(str(message.get('created_at') or ''))
        sections.append(
            '<section class="turn">'
            f'<div class="who">{html.escape(speaker)}<span class="when">{when}</span></div>'
            f'<div class="body">{"".join(body)}</div>'
            '</section>'
        )
    return (
        f'<!doctype html>\n<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{html.escape(title)}</title>\n<style>\n{_EXPORT_CSS}\n</style>\n</head>\n<body>\n'
        f'<h1>{html.escape(title)}</h1>\n'
        f'<p class="meta">{html.escape(str(conv.get("created_at") or ""))} · '
        f'{html.escape(t("ai.exportMessages", n=len(messages)))}</p>\n'
        f'{"".join(sections)}\n</body>\n</html>\n'
    )


class TranscriptMixin:
    # ── conversations ──────────────────────────────────────────────────────────

    def create_conversation(
        self, account: str, title: str = '', conversation_id: str = '', project: str = '', mode: str = 'build'
    ) -> dict:
        """Open one conversation, tagged with the project it started in (``''`` = no project)."""
        conversation_id = conversation_id or new_id('conv')
        now = utc_now()
        self._run(
            'INSERT INTO conversations (id, account, title, project, mode, created_at, updated_at)'
            ' VALUES (?,?,?,?,?,?,?)',
            (conversation_id, account, title, str(project or ''), str(mode or 'build'), now, now),
        )
        return self.get_conversation(conversation_id, account)

    @staticmethod
    def _decode_conversation(row) -> dict:
        data = row_dict(row)
        if not data:
            return {}
        data['skills'] = json.loads(data.get('skills') or '[]')
        return data

    def get_conversation(self, conversation_id: str, account: str = '') -> dict:
        if not conversation_id:
            return {}
        sql = 'SELECT * FROM conversations WHERE id=?'
        args = [conversation_id]
        if account:
            sql += ' AND account=?'
            args.append(account)
        return self._decode_conversation(self._db.execute(sql, args).fetchone())

    def list_conversations(
        self,
        account: str,
        *,
        query: str = '',
        archived: bool = False,
        limit: int = 50,
        offset: int = 0,
        project: str | None = None,
    ) -> list[dict]:
        """List conversations, optionally scoped to one project tag.

        ``project=None`` means "no opinion" (diagnostics, tests); ``project=''`` means the
        account-level list, and a root path means that project's conversations — the scope switch a
        project open/close performs. The tag is a column, not a second database: a transcript is
        personal data and must not travel inside a folder the user may hand to someone else.
        """
        sql = 'SELECT * FROM conversations WHERE account=? AND archived=?'
        args: list = [account, 1 if archived else 0]
        if project is not None:
            sql += ' AND COALESCE(project, ?)=?'
            args.extend(['', project or ''])
        if query:
            # Escape LIKE metacharacters so a title search is literal.
            escaped = query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            sql += " AND title LIKE ? ESCAPE '\\'"
            args.append(f'%{escaped}%')
        sql += ' ORDER BY pinned DESC, updated_at DESC LIMIT ? OFFSET ?'
        args.extend([limit, offset])
        with self._lock:
            return [self._decode_conversation(row) for row in self._db.execute(sql, args).fetchall()]

    def patch_conversation(self, conversation_id: str, account: str, **fields) -> dict:
        allowed = {
            'title',
            'pinned',
            'archived',
            'provider',
            'model',
            'skills',
            'mode',
            'workspace_dir',
            'workspace_group',
            'workspace_label',
        }
        updates = {key: value for key, value in fields.items() if key in allowed}
        if 'skills' in updates:
            updates['skills'] = json.dumps(list(updates['skills'] or []), ensure_ascii=False)
        if not updates:
            return self.get_conversation(conversation_id, account)
        updates['updated_at'] = utc_now()
        assignments = ', '.join(f'{key}=?' for key in updates)
        self._run(
            f'UPDATE conversations SET {assignments} WHERE id=? AND account=?',
            (*updates.values(), conversation_id, account),
        )
        return self.get_conversation(conversation_id, account)

    def delete_conversation(self, conversation_id: str, account: str) -> bool:
        with self._lock:
            self._db.execute('DELETE FROM conversations WHERE id=? AND account=?', (conversation_id, account))
            # Conversation ids are globally unique; only the tables that carry an account column
            # can be scoped by it (messages deliberately have no account column of their own).
            self._db.execute('DELETE FROM messages WHERE conversation_id=?', (conversation_id,))
            self._db.execute(
                'DELETE FROM turn_events WHERE turn_id IN (SELECT id FROM turns WHERE conversation_id=?)',
                (conversation_id,),
            )
            self._db.execute(
                'DELETE FROM turn_commands WHERE turn_id IN (SELECT id FROM turns WHERE conversation_id=?)',
                (conversation_id,),
            )
            for table in ('artifacts', 'usage', 'files', 'turns', 'pending_calls', 'turn_inbox'):
                self._db.execute(
                    f'DELETE FROM {table} WHERE conversation_id=? AND account=?', (conversation_id, account)
                )
            self._db.execute('DELETE FROM agent_steps WHERE conversation_id=?', (conversation_id,))
            self._db.commit()
        return True

    def export_conversation(self, conversation_id: str, account: str, fmt: str = 'json') -> str:
        conv = self.get_conversation(conversation_id, account)
        messages = self.list_messages(conversation_id)
        if fmt == 'md':
            lines = [f'# {conv.get("title") or "Conversation"}', '']
            for message in messages:
                speaker = {'user': 'User', 'assistant': 'Assistant'}.get(message['role'], message['role'])
                from ._compat import message_text

                lines.extend([f'## {speaker} · {message["created_at"]}', '', message_text(message), ''])
            return '\n'.join(lines)
        if fmt == 'html':
            return _html_export(conv, messages)
        return json.dumps({'conversation': conv, 'messages': messages}, ensure_ascii=False, indent=2)

    # ── messages ───────────────────────────────────────────────────────────────

    def next_seq(self, conversation_id: str) -> int:
        with self._lock:
            row = self._db.execute(
                'SELECT COALESCE(MAX(seq), 0) + 1 AS n FROM messages WHERE conversation_id=?',
                (conversation_id,),
            ).fetchone()
        return int(row['n'])

    def append_message(
        self,
        conversation_id: str,
        turn_id: str,
        role: str,
        blocks: list,
        meta: dict | None = None,
        status: str = 'done',
        message_id: str = '',
    ) -> dict:
        message_id = message_id or new_id('msg')
        seq = self.next_seq(conversation_id)
        meta = meta or {}
        self._run(
            """INSERT INTO messages (id, conversation_id, turn_id, role, status, seq, blocks, meta, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                message_id,
                conversation_id,
                turn_id,
                role,
                status,
                seq,
                json.dumps(blocks, ensure_ascii=False),
                json.dumps(meta, ensure_ascii=False),
                utc_now(),
            ),
        )
        self._run('UPDATE conversations SET updated_at=? WHERE id=?', (utc_now(), conversation_id))
        return self.get_message(message_id)

    def get_message(self, message_id: str) -> dict:
        row = self._db.execute('SELECT * FROM messages WHERE id=?', (message_id,)).fetchone()
        return self._decode_message(row)

    def delete_message(self, message_id: str) -> bool:
        cursor = self._run('DELETE FROM messages WHERE id=?', (message_id,))
        return cursor.rowcount > 0

    def list_conversations_all(self) -> list[dict]:
        with self._lock:
            return [row_dict(row) for row in self._db.execute('SELECT id FROM conversations').fetchall()]

    @staticmethod
    def _decode_message(row) -> dict:
        data = row_dict(row)
        if not data:
            return {}
        data['blocks'] = json.loads(data.get('blocks') or '[]')
        data['meta'] = json.loads(data.get('meta') or '{}')
        return data

    def list_messages(self, conversation_id: str, limit: int = 0, before_seq: int = 0) -> list[dict]:
        """Rows in transcript order; ``limit`` keeps the LATEST page and ``before_seq`` pages back.

        A cursor is a position, not a count: ``before_seq`` names the oldest row the reader already
        holds, so a row written while they read does not shift the next page.
        """
        sql = 'SELECT * FROM messages WHERE conversation_id=?'
        args: list = [conversation_id]
        if before_seq:
            sql += ' AND seq < ?'
            args.append(int(before_seq))
        sql += ' ORDER BY seq DESC'
        if limit:
            sql += ' LIMIT ?'
            args.append(int(limit))
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
            if limit and rows:
                # A turn's rows are contiguous: a page that starts mid-turn would fold into two
                # bubbles, so the oldest picked row's earlier siblings join the page.
                oldest = rows[-1]
                turn_id = str(oldest['turn_id'] or '')
                if turn_id:
                    extra = self._db.execute(
                        'SELECT * FROM messages WHERE conversation_id=? AND seq<? AND turn_id=? ORDER BY seq DESC',
                        (conversation_id, int(oldest['seq']), turn_id),
                    ).fetchall()
                    # `rows` is newest-first; the earlier siblings belong at its tail, so the one
                    # reverse at the end still yields transcript order.
                    rows = list(rows) + list(extra)
        return [self._decode_message(row) for row in reversed(rows)]

    def last_message(self, conversation_id: str, role: str = '') -> dict:
        sql = 'SELECT * FROM messages WHERE conversation_id=?'
        args: list = [conversation_id]
        if role:
            sql += ' AND role=?'
            args.append(role)
        sql += ' ORDER BY seq DESC LIMIT 1'
        return self._decode_message(self._db.execute(sql, args).fetchone())

    def update_message(self, message_id: str, *, blocks=None, meta=None, status: str = '') -> dict:
        updates: dict = {}
        if blocks is not None:
            updates['blocks'] = json.dumps(blocks, ensure_ascii=False)
        if meta is not None:
            updates['meta'] = json.dumps(meta, ensure_ascii=False)
        if status:
            updates['status'] = status
        if updates:
            assignments = ', '.join(f'{key}=?' for key in updates)
            self._run(f'UPDATE messages SET {assignments} WHERE id=?', (*updates.values(), message_id))
        return self.get_message(message_id)

    def settle_streams(self, conversation_id: str, status: str = 'interrupted') -> int:
        """Mark unfinished rows when a client disconnects — no vanished answers on reload."""
        cursor = self._run(
            "UPDATE messages SET status=? WHERE conversation_id=? AND status='streaming'",
            (status, conversation_id),
        )
        return cursor.rowcount

    # ── turns and their durable log ────────────────────────────────────────────

    def create_turn(
        self,
        turn_id: str,
        conversation_id: str,
        account: str,
        *,
        provider: str = '',
        model: str = '',
        skills=None,
    ) -> dict:
        now = utc_now()
        self._run(
            """INSERT INTO turns (id, conversation_id, account, state, provider, model, skills,
               created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                turn_id,
                conversation_id,
                account,
                TURN.start,
                provider,
                model,
                json.dumps(list(skills or []), ensure_ascii=False),
                now,
                now,
            ),
        )
        return self.get_turn(turn_id)

    @staticmethod
    def _decode_turn(row) -> dict:
        data = row_dict(row)
        if data:
            data['skills'] = json.loads(data.get('skills') or '[]')
        return data

    def get_turn(self, turn_id: str, account: str = '') -> dict:
        sql = 'SELECT * FROM turns WHERE id=?'
        args: list = [turn_id]
        if account:
            sql += ' AND account=?'
            args.append(account)
        return self._decode_turn(self._db.execute(sql, args).fetchone())

    def list_turns(self, conversation_id: str, account: str = '', limit: int = 20) -> list[dict]:
        sql = 'SELECT * FROM turns WHERE conversation_id=?'
        args: list = [conversation_id]
        if account:
            sql += ' AND account=?'
            args.append(account)
        sql += ' ORDER BY created_at DESC LIMIT ?'
        args.append(limit)
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [self._decode_turn(row) for row in rows]

    def active_turn(self, conversation_id: str, account: str = '') -> dict:
        """The turn a reconnecting client should subscribe to, or ``{}``.

        ``awaiting_user`` is not an active stream: its durable card comes from ``pending_calls``.
        """
        sql = "SELECT * FROM turns WHERE conversation_id=? AND state NOT IN ('settled','interrupted','awaiting_user')"
        args: list = [conversation_id]
        if account:
            sql += ' AND account=?'
            args.append(account)
        sql += ' ORDER BY updated_at DESC LIMIT 1'
        return self._decode_turn(self._db.execute(sql, args).fetchone())

    def set_turn_state(
        self, turn_id: str, state: str, *, stop_reason: str | None = None, error: str | None = None
    ) -> dict:
        updates: dict = {'state': state, 'updated_at': utc_now()}
        if stop_reason is not None:
            updates['stop_reason'] = stop_reason
        if error is not None:
            updates['error'] = error
        assignments = ', '.join(f'{key}=?' for key in updates)
        self._run(f'UPDATE turns SET {assignments} WHERE id=?', (*updates.values(), turn_id))
        return self.get_turn(turn_id)

    def set_turn_origin(self, turn_id: str, *, provider: str = '', model: str = '', skills=None) -> dict:
        """Record the RESOLVED origin once the engine knows it (a restart resumes the same model)."""
        self._run(
            'UPDATE turns SET provider=?, model=?, skills=?, updated_at=? WHERE id=?',
            (provider, model, json.dumps(list(skills or []), ensure_ascii=False), utc_now(), turn_id),
        )
        return self.get_turn(turn_id)

    def set_turn_skills(self, turn_id: str, skills) -> dict:
        """Replace the turn's activation list (a tool-loaded skill changes it mid-turn)."""
        self._run(
            'UPDATE turns SET skills=?, updated_at=? WHERE id=?',
            (json.dumps(list(skills or []), ensure_ascii=False), utc_now(), turn_id),
        )
        return self.get_turn(turn_id)

    def append_turn_event(self, turn_id: str, payload: dict) -> int:
        """Append one event to a turn's durable log; the next slot is MAX(seq)+1, never COUNT(*)."""
        with self._lock:
            row = self._db.execute('SELECT COALESCE(MAX(seq), 0) FROM turn_events WHERE turn_id=?', (turn_id,))
            seq = int(row.fetchone()[0]) + 1
            self._db.execute(
                'INSERT INTO turn_events (turn_id, seq, payload, created_at) VALUES (?,?,?,?)',
                (turn_id, seq, json.dumps(payload, ensure_ascii=False, default=str), utc_now()),
            )
            self._db.commit()
        return seq

    def last_turn_event_seq(self, turn_id: str) -> int:
        with self._lock:
            row = self._db.execute('SELECT COALESCE(MAX(seq), 0) FROM turn_events WHERE turn_id=?', (turn_id,))
            return int(row.fetchone()[0])

    def turn_events(self, turn_id: str, after: int = 0, limit: int = 2000) -> list[dict]:
        """Events after ``after``, in order — the reattach path (``after=last_seq``)."""
        with self._lock:
            rows = self._db.execute(
                'SELECT seq, payload FROM turn_events WHERE turn_id=? AND seq>? ORDER BY seq LIMIT ?',
                (turn_id, int(after or 0), limit),
            ).fetchall()
        return [{'seq': int(row['seq']), **json.loads(row['payload'])} for row in rows]

    def settle_interrupted_turns(self) -> int:
        """Boot recovery: a turn that was mid-flight has no runner any more. A turn ``awaiting_user``
        is NOT interrupted — its question is the durable interrupt ADR-003 keeps answerable.

        The turn row is only half of the state: its assistant message is still ``streaming`` in the
        transcript, and the panel paints that status. Both move here, or a settled turn reopens as a
        half-written answer.
        """
        cursor = self._run(
            "UPDATE turns SET state='interrupted', updated_at=? "
            "WHERE state NOT IN ('settled','interrupted','awaiting_user')",
            (utc_now(),),
        )
        self._run("UPDATE messages SET status='interrupted' WHERE status='streaming'", ())
        return cursor.rowcount

    def settle_turn(self, turn_id: str) -> bool:
        """One turn a reader found without a live runner: interrupt it and its conversation's rows."""
        with self._lock:
            row = self._db.execute('SELECT conversation_id FROM turns WHERE id=?', (turn_id,)).fetchone()
        if row is None:
            return False
        cursor = self._run(
            "UPDATE turns SET state='interrupted', updated_at=? "
            "WHERE id=? AND state NOT IN ('settled','interrupted','awaiting_user')",
            (utc_now(), turn_id),
        )
        if cursor.rowcount:
            self.settle_streams(str(row['conversation_id']))
        return bool(cursor.rowcount)

    # ── pending calls (the durable interrupt) ─────────────────────────────────

    def save_pending_call(
        self,
        *,
        call_id: str,
        conversation_id: str,
        account: str,
        turn_id: str,
        kind: str,
        tool: str = '',
        args: dict | None = None,
        provider: str = '',
        model: str = '',
        skills=None,
    ) -> dict:
        """Persist an interrupt. A question that exists only in memory dies with the process."""
        self._run(
            """INSERT INTO pending_calls (call_id, conversation_id, account, turn_id, kind, tool,
               args, provider, model, skills, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                call_id,
                conversation_id,
                account,
                turn_id,
                kind,
                tool,
                json.dumps(args or {}, ensure_ascii=False, default=str),
                provider,
                model,
                json.dumps(list(skills or []), ensure_ascii=False),
                utc_now(),
            ),
        )
        return self.get_pending_call(call_id, account)

    @staticmethod
    def _decode_pending(row) -> dict:
        data = row_dict(row)
        if not data:
            return {}
        data['args'] = json.loads(data.get('args') or '{}')
        data['skills'] = json.loads(data.get('skills') or '[]')
        return data

    def get_pending_call(self, call_id: str, account: str = '') -> dict:
        sql = 'SELECT * FROM pending_calls WHERE call_id=?'
        args: list = [call_id]
        if account:
            sql += ' AND account=?'
            args.append(account)
        return self._decode_pending(self._db.execute(sql, args).fetchone())

    def pending_calls(self, conversation_id: str, account: str = '') -> list[dict]:
        sql = 'SELECT * FROM pending_calls WHERE conversation_id=?'
        args: list = [conversation_id]
        if account:
            sql += ' AND account=?'
            args.append(account)
        sql += ' ORDER BY created_at'
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [self._decode_pending(row) for row in rows]

    def pending_calls_all(self, account: str) -> list[dict]:
        """Every card waiting on this account, with its conversation's title for the tray."""
        if not account:
            return []
        with self._lock:
            rows = self._db.execute(
                """SELECT p.*, c.title AS conversation_title
                   FROM pending_calls p LEFT JOIN conversations c ON c.id=p.conversation_id
                   WHERE p.account=? ORDER BY p.created_at""",
                (account,),
            ).fetchall()
        return [self._decode_pending(row) for row in rows]

    def claim_pending_call(self, call_id: str, account: str = '') -> dict:
        """Take an interrupt exactly once. A second answer for the same call gets nothing.

        Answering is a command, not an event: two clicks (or two tabs) must not execute the
        approved tool twice, so the row is selected and deleted under one lock.
        """
        with self._lock:
            pending = self.get_pending_call(call_id, account)
            if pending:
                self._db.execute('DELETE FROM pending_calls WHERE call_id=?', (call_id,))
                self._db.commit()
        return pending

    # ── commands and the inbox ────────────────────────────────────────────────

    def add_turn_command(self, turn_id: str, kind: str, payload: dict | None = None) -> None:
        """Persist one command for a running turn. ``stop`` is the first; the runner consumes it."""
        self._run(
            'INSERT INTO turn_commands (turn_id, kind, payload, created_at) VALUES (?,?,?,?)',
            (turn_id, kind, json.dumps(payload or {}, ensure_ascii=False, default=str), utc_now()),
        )

    def take_turn_commands(self, turn_id: str) -> list[tuple[str, dict]]:
        """Every pending command for a turn, removed — one consumer, one delivery."""
        with self._lock:
            rows = self._db.execute(
                'SELECT kind, payload FROM turn_commands WHERE turn_id=? ORDER BY created_at', (turn_id,)
            ).fetchall()
            if rows:
                self._db.execute('DELETE FROM turn_commands WHERE turn_id=?', (turn_id,))
                self._db.commit()
        return [(str(row['kind']), json.loads(row['payload'] or '{}')) for row in rows]

    def enqueue_turn(self, conversation_id: str, account: str, payload: dict) -> dict:
        """A message that arrived while a question waits. Its request is stored WITHOUT the key."""
        inbox_id = new_id('mailbox')
        self._run(
            'INSERT INTO turn_inbox (id, conversation_id, account, payload, created_at) VALUES (?,?,?,?,?)',
            (inbox_id, conversation_id, account, json.dumps(payload, ensure_ascii=False, default=str), utc_now()),
        )
        return self.get_inbox_message(inbox_id, account)

    @staticmethod
    def _decode_inbox(row) -> dict:
        data = row_dict(row)
        if not data:
            return {}
        data['payload'] = json.loads(data.get('payload') or '{}')
        return data

    def get_inbox_message(self, inbox_id: str, account: str = '') -> dict:
        sql = 'SELECT * FROM turn_inbox WHERE id=?'
        args: list = [inbox_id]
        if account:
            sql += ' AND account=?'
            args.append(account)
        return self._decode_inbox(self._db.execute(sql, args).fetchone())

    def inbox(self, conversation_id: str, account: str = '') -> list[dict]:
        sql = 'SELECT * FROM turn_inbox WHERE conversation_id=?'
        args: list = [conversation_id]
        if account:
            sql += ' AND account=?'
            args.append(account)
        sql += ' ORDER BY created_at'
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [self._decode_inbox(row) for row in rows]

    def take_inbox(self, inbox_id: str, account: str = '') -> dict:
        """Take one queued message for execution — once, like an interrupt."""
        with self._lock:
            queued = self.get_inbox_message(inbox_id, account)
            if queued:
                self._db.execute('DELETE FROM turn_inbox WHERE id=?', (inbox_id,))
                self._db.commit()
        return queued
