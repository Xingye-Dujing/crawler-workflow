"""The conversation's working folder: state, the directory picker, and the binding.

Split out of ``api/ai_workspace.py`` when that module crossed its size budget, the same way
``api/ai_library.py`` was. The URLs, methods and answers are unchanged: ``register`` adds the
routes to the SAME blueprint, so ``/api/ai/ws`` keeps one prefix and one error envelope.

A folder is always addressed by something the browser legitimately holds — a conversation id, an
artifact-group id, or a path the USER just picked. A page that names a folder by a chat already
bound to it (the sidebar's "new chat here" and its drag-to-move) never receives the path at all;
the server resolves it from the anchor row, which must belong to the same account.
"""

from __future__ import annotations

from ai.errors import AIError as HostError
from ai_host.conversation_view import public_conversation, workspace_kind
from ai_host.harness.errors import HarnessError
from flask import jsonify, request

from i18n import t

#: The prefix of the blueprint these routes join (``api.ai_workspace`` owns it).
URL_PREFIX = '/api/ai/ws'


def register(blueprint, *, manager, account, body, not_found, error, host_refusal) -> None:
    """Add the ``/workspace`` and per-conversation ``/workspace`` routes to *blueprint*."""

    def _admin_refusal():
        """Binding a folder is a machine-level act; a non-admin account is refused by name."""
        from runtime import policy

        if policy.may_administer_machine():
            return None
        refusal = policy.machine_refusal_key()
        return jsonify({'ok': False, 'error': t(refusal), 'key': refusal}), 403

    @blueprint.get('/workspace')
    def workspace_get():
        space = manager.workspace(account())
        conversation_id = str(request.args.get('conversation_id') or '').strip()
        if conversation_id and not space.store.get_conversation(conversation_id, account()):
            return not_found('conversation.unknown', conversation_id)
        return jsonify({'ok': True, 'workspace': space.workspace(account(), conversation_id).describe()})

    @blueprint.post('/workspace')
    def workspace_set():
        refusal = _admin_refusal()
        if refusal is not None:
            return refusal
        space = manager.workspace(account()).workspace(account())
        try:
            path = str(body().get('path') or '').strip()
            state = space.clear_root() if not path else space.set_root(path)
        except HarnessError as exc:
            return error(exc)
        return jsonify({'ok': True, 'workspace': state})

    @blueprint.post('/conversations/<conversation_id>/workspace')
    def conversation_workspace(conversation_id):
        refusal = _admin_refusal()
        if refusal is not None:
            return refusal
        payload = body()
        workspace = manager.workspace(account())
        if not workspace.store.get_conversation(conversation_id, account()):
            return not_found('conversation.unknown', conversation_id)
        space = workspace.workspace(account(), conversation_id)
        try:
            # A move by folder IDENTITY, not by a path: dropping a chat on a sidebar group names a
            # conversation already in that folder that the browser can see. The path stays on the
            # server, and a source id from another account is a 404 like any other.
            source_id = str(payload.get('from_conversation') or '').strip()
            group_id = str(payload.get('group_id') or '').strip()
            if source_id:
                source = workspace.store.get_conversation(source_id, account())
                if not source:
                    return not_found('conversation.unknown', source_id)
                # A chat's own sandbox is not a project folder, and it is also the one label that
                # means "no group": moving into it would invent a group named after a chat id.
                if not str(source.get('workspace_dir') or '') or workspace_kind(source) == 'auto':
                    return jsonify(
                        {'ok': False, 'error': t('workspace.groupRefused'), 'key': 'workspace.groupRefused'}
                    ), 400
                state = space.set_root(
                    str(source.get('workspace_dir') or ''),
                    label=str(source.get('workspace_label') or ''),
                    group=str(source.get('workspace_group') or ''),
                )
            elif group_id:
                group = workspace.host.artifact_group(account(), group_id)
                if group is None:
                    return jsonify(
                        {'ok': False, 'error': t('workspace.groupRefused'), 'key': 'workspace.groupRefused'}
                    ), 404
                state = space.mount_group(group)
            else:
                path = str(payload.get('path') or '').strip()
                state = space.clear_root() if not path else space.set_root(path)
        except HarnessError as exc:
            return error(exc)
        # The row is the browser's copy of the group: returning it with the new label and kind lets
        # the sidebar move the conversation even when the list refresh that follows fails.
        row = workspace.store.get_conversation(conversation_id, account())
        return jsonify({'ok': True, 'workspace': state, 'conversation': public_conversation(row)})

    @blueprint.get('/workspace/browse')
    def workspace_browse():
        from ai import workspace as folders

        space = manager.workspace(account())
        conversation_id = str(request.args.get('conversation_id') or '').strip()
        if conversation_id:
            # The dialog opens where the conversation already is; the server resolves that path,
            # so the browser never needs to have been told it.
            if not space.store.get_conversation(conversation_id, account()):
                return not_found('conversation.unknown', conversation_id)
            space = space.workspace(account(), conversation_id)
        else:
            space = space.workspace(account())
        try:
            listing = folders.browse(str(request.args.get('path') or ''), start_folder=space.root())
        except HostError as exc:
            return host_refusal(exc)
        return jsonify({'ok': True, **listing})

    @blueprint.post('/workspace/pick')
    def workspace_pick():
        from ai import workspace as folders

        space = manager.workspace(account()).workspace(account())
        try:
            picked = folders.pick_folder(str(body().get('start') or ''), start_folder=space.root())
        except HostError as exc:
            return host_refusal(exc)
        return jsonify({'ok': True, **picked})
