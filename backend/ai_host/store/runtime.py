"""The external-agent columns: which runtime a conversation runs on, and its saved session.

Kept out of ``transcript`` because it is one fact with one writer: the runtime picker chooses a
conversation's runtime, and a turn records the CLI's own session id so the next turn can reattach
instead of re-sending the history. The session id is a storage key of the child process, never a
credential.
"""

from __future__ import annotations


class RuntimeMixin:
    def set_conversation_runtime(self, conversation_id: str, account: str, runtime: str, scope: str = '') -> dict:
        """Remember the runtime and the scope a conversation was last sent with."""
        self._run(
            'UPDATE conversations SET runtime=?, scope=? WHERE id=? AND account=?',
            (str(runtime or ''), str(scope or ''), str(conversation_id or ''), str(account or '')),
        )
        return self.get_conversation(conversation_id, account)

    def last_runtime_session(self, conversation_id: str, account: str, runtime: str) -> str:
        """The newest live session id this conversation's runtime left, or ``''``.

        Filtered by runtime on purpose: switching runtimes must not hand one CLI's session id to
        another. A session that the runtime no longer knows is detected later, by a failed load.
        """
        if not conversation_id or not runtime:
            return ''
        row = self._db.execute(
            'SELECT runtime_session FROM turns'
            " WHERE conversation_id=? AND account=? AND provider=? AND runtime_session<>''"
            ' ORDER BY created_at DESC LIMIT 1',
            (str(conversation_id), str(account or ''), str(runtime)),
        ).fetchone()
        return str(row['runtime_session'] or '') if row is not None else ''

    def set_turn_runtime_session(self, turn_id: str, session_id: str) -> None:
        self._run(
            'UPDATE turns SET runtime_session=? WHERE id=?',
            (str(session_id or ''), str(turn_id or '')),
        )
