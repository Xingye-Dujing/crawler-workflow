"""How a stored conversation is shown to the browser: its label, never its server path."""

from __future__ import annotations


def public_conversation(row: dict) -> dict:
    """One conversation as the browser may see it: the display label, never the server path.

    ``workspace_dir`` is an absolute path into the account's tree; the panel shows the label and
    the workspace tools read the row on the server. Handing every signed-in browser the path is
    reconnaissance for a traversal, exactly like the export folder's absolute path.
    """
    clean = dict(row or {})
    clean.pop('workspace_dir', None)
    return clean


def repair_conversation_title(workspace, row: dict, account: str) -> dict:
    """Old chats were saved with only an id as their title. Give them the first user turn as an
    alias the next time the panel reads them; a title the user chose is never touched."""
    title = str((row or {}).get('title') or '')
    if title and not title.startswith('conv_'):
        return row
    messages = workspace.store.list_messages(str(row.get('id') or ''))
    texts = [
        str(block.get('text') or '')
        for message in messages
        if str(message.get('role') or '') == 'user'
        for block in (message.get('blocks') or [])
        if str(block.get('type') or '') == 'text'
    ]
    if not texts:
        texts = [
            str(block.get('text') or '')
            for message in messages
            if str(message.get('role') or '') == 'assistant'
            for block in (message.get('blocks') or [])
            if str(block.get('type') or '') == 'text'
            and not str(block.get('text') or '').startswith(('run=', '这次回答还在生成中', 'This answer is still'))
        ]
    alias = ' '.join(texts).strip()[:28] or str(row.get('created_at') or '').replace('T', ' ')[:16]
    if not alias:
        return row
    return workspace.store.patch_conversation(str(row['id']), account, title=alias) or row
