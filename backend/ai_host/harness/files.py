"""The conversation's working folder: which directory the panel shows and how it is bound.

This replaces the old ``Workspace`` class only for the surface the routes use. The agent's own file
verbs are no longer here: the harness backend gives the model a rooted filesystem, and duplicating
``list/read/write/run`` beside it would create two answers to "what may the agent touch".

The binding lives in the conversation row (or the account's preference when there is no
conversation), so switching conversations switches folders. Every path is resolved and must be an
existing directory; a missing path is refused by name instead of being created silently.
"""

from __future__ import annotations

from pathlib import Path

from ai_host.conversation_view import workspace_kind
from ai_host.harness.errors import HarnessError


def _folder_name(folder: str) -> str:
    """The folder's own name, for a chip that must not print a path.

    ``Path('D:\\').name`` is empty, so a folder that IS a filesystem root falls back to the root's
    own spelling instead of rendering a blank chip over a configured folder.
    """
    if not folder:
        return ''
    return Path(folder).name or folder.strip('\\/')


class WorkspaceView:
    def __init__(self, store, account: str, conversation_id: str = '', base_dir: str | Path | None = None):
        self.store = store
        self.account = str(account or 'default')
        self.conversation_id = str(conversation_id or '')
        self.base_dir = Path(base_dir) if base_dir else None

    def _conversation(self) -> dict:
        if not self.conversation_id:
            return {}
        return self.store.get_conversation(self.conversation_id, self.account) or {}

    def describe(self) -> dict:
        folder = self.root()
        conversation = self._conversation()
        state = {
            # The chip shows a name, not the path: the browser used to read a ``folder_name``
            # nothing sent, so a bound folder still rendered as “choose folder”.
            'folder_name': _folder_name(folder),
            'configured': bool(folder),
            'exists': bool(folder and Path(folder).is_dir()),
            'capability': 'workspace_folder',
            'conversation_id': self.conversation_id,
            'workspace_kind': workspace_kind(conversation) if conversation else '',
            'group': str(conversation.get('workspace_group') or ''),
            'label': str(conversation.get('workspace_label') or ''),
        }
        if not self.conversation_id:
            # A conversation's folder is named by its label, never by its disk location: listing
            # many chats must not hand the browser where each one lives. The account default is
            # different — it is the picker's starting point and belongs to the person, not a chat.
            state['folder'] = folder
        return state

    def root(self) -> str:
        conversation = self._conversation()
        bound = str(conversation.get('workspace_dir') or '')
        if bound:
            return bound
        return str(self.store.get_pref(self.account, 'workspace.root', '') or '')

    def set_root(self, path: str, *, label: str = '', group: str = '') -> dict:
        candidate = Path(str(path or '')).expanduser()
        try:
            resolved = candidate.resolve(strict=True)
        except (OSError, RuntimeError) as exc:
            raise HarnessError(
                'workspace.pathMissing', kind='not_found', key='workspace.pathMissing', detail=str(exc)
            ) from exc
        if not resolved.is_dir():
            raise HarnessError('workspace.notDirectory', kind='not_found', key='workspace.notDirectory')
        if self.conversation_id:
            self.store.patch_conversation(
                self.conversation_id,
                self.account,
                workspace_dir=str(resolved),
                workspace_group=str(group or ''),
                workspace_label=str(label or resolved.name),
            )
        else:
            self.store.set_pref(self.account, 'workspace.root', str(resolved))
        return self.describe()

    def clear_root(self) -> dict:
        if self.conversation_id:
            self.store.patch_conversation(
                self.conversation_id, self.account, workspace_dir='', workspace_group='', workspace_label=''
            )
        else:
            self.store.set_pref(self.account, 'workspace.root', '')
        return self.describe()

    def ensure_default(self) -> dict:
        """Give a conversation its own folder under the account's workspace tree."""
        if not self.conversation_id or self.base_dir is None:
            return self.describe()
        conversation = self._conversation()
        if not conversation:
            raise HarnessError(
                'workspace.unknownConversation',
                kind='not_found',
                key='workspace.unknownConversation',
                detail=self.conversation_id,
            )
        if str(conversation.get('workspace_group') or ''):
            return self.describe()
        existing = str(conversation.get('workspace_dir') or '')
        if existing and Path(existing).is_dir():
            return self.describe()
        preferred = str(self.store.get_pref(self.account, 'workspace.root', '') or '')
        if preferred and Path(preferred).is_dir():
            self.store.patch_conversation(
                self.conversation_id,
                self.account,
                workspace_dir=preferred,
                workspace_group='',
                workspace_label=Path(preferred).name,
            )
            return self.describe()
        folder = (self.base_dir / self.conversation_id).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        self.store.patch_conversation(
            self.conversation_id,
            self.account,
            workspace_dir=str(folder),
            workspace_group='',
            workspace_label=folder.name,
        )
        return self.describe()

    def mount_group(self, group) -> dict:
        """Bind one host artifact group as this conversation's read-only root."""
        if not self.conversation_id:
            raise HarnessError('workspace.needsConversation', kind='refused', key='workspace.needsConversation')
        root = str(getattr(group, 'root', '') or '')
        if not root or not Path(root).is_dir():
            from i18n import t

            raise HarnessError(t('workspace.groupRefused'), kind='not_found', key='workspace.groupRefused', detail=root)
        return self.set_root(
            root, label=str(getattr(group, 'label', '') or ''), group=str(getattr(group, 'id', '') or '')
        )
