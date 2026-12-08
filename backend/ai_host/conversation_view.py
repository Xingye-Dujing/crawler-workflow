"""How a stored conversation is shown to the browser: its label, never its server path."""

from __future__ import annotations


def workspace_kind(row: dict) -> str:
    """How a conversation's working folder reads as a sidebar group.

    ``auto`` is the conversation's own sandbox directory: ``ensure_default`` creates
    ``workspaces/<conversation id>`` for a chat whose account has no default root and labels it
    with that id. It is a private scratch folder, not a project the reader chose, so the sidebar
    keeps every one of them in a single ungrouped bucket instead of one group per chat.
    """
    label = str((row or {}).get('workspace_label') or '').strip()
    if not label:
        return ''
    if str((row or {}).get('workspace_group') or '').strip():
        return 'group'
    if label == str((row or {}).get('id') or ''):
        return 'auto'
    return 'folder'


def public_conversation(row: dict) -> dict:
    """One conversation as the browser may see it: the display label, never the server path.

    ``workspace_dir`` is an absolute path into the account's tree; the panel shows the label and
    the workspace tools read the row on the server. Handing every signed-in browser the path is
    reconnaissance for a traversal, exactly like the export folder's absolute path.
    """
    clean = dict(row or {})
    clean.pop('workspace_dir', None)
    clean['workspace_kind'] = workspace_kind(clean)
    return clean


def pending_questions(workspace, conversation_id: str, account: str) -> list[dict]:
    """Unanswered question cards as the panel restores them.

    The framework persists the interrupt (``pending_calls``), but the browser's card shape is
    ``{id, message_id, questions}``. The assistant row that asked is found from its ``tool_use``
    block, so a reload attaches the card to the same bubble instead of appending a new one.
    """
    owner: dict[str, str] = {}
    for message in workspace.store.list_messages(conversation_id):
        for block in message.get('blocks') or ():
            if isinstance(block, dict) and block.get('type') == 'tool_use' and block.get('id'):
                owner[str(block['id'])] = str(message.get('id') or '')
                if block.get('pending_id'):
                    owner[str(block['pending_id'])] = str(message.get('id') or '')
    rows = []
    for call in workspace.store.pending_calls(conversation_id, account):
        if str(call.get('kind') or '') != 'question':
            continue
        questions = (call.get('args') or {}).get('questions') or []
        if not questions:
            continue
        call_id = str(call.get('call_id') or '')
        tool_call_id = str((call.get('args') or {}).get('tool_call_id') or '')
        rows.append(
            {
                'id': call_id,
                'call_id': call_id,
                'turn_id': str(call.get('turn_id') or ''),
                'message_id': owner.get(call_id, '') or owner.get(tool_call_id, ''),
                'questions': questions,
            }
        )
    return rows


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
