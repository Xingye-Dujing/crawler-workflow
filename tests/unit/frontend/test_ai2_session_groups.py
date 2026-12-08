"""The session sidebar groups by working folder, and the folder panel edits the open chat.

The grouping itself is a pure module, driven by a node harness; the pins around it keep the
wiring honest: the adapter carries the folder identity, a row can move itself, and one dialog
serves both the panel and the row.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from node_runner import run_node

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / 'ai_ui' / 'src'
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_ai2_groups.mjs'


def _listing() -> str:
    elements = SRC / 'components' / 'assistant-ui' / 'elements'
    return '\n'.join(
        (elements / name).read_text(encoding='utf-8')
        for name in ('thread-list.aui.tsx', 'thread-list-item-more.aui.tsx')
    )


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
def test_the_sidebar_groups_by_folder():
    proc = run_node(str(HARNESS))
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-1200:]
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert result['checks'] >= 15


def test_the_thread_adapter_carries_the_folder_identity():
    app = (SRC / 'App.tsx').read_text(encoding='utf-8')
    assert 'workspaceKind: row.workspace_kind' in app
    assert 'workspaceLabel: row.workspace_label' in app
    assert 'custom:' in app, 'the runtime reads folder identity from the thread item custom metadata'


def test_the_sidebar_draws_folder_headers_and_filters_both_names():
    listing = _listing()
    header = (SRC / 'SessionGroupHeader.tsx').read_text(encoding='utf-8')
    assert 'groupSessions(' in listing
    assert 'aria-expanded' in header and 'aria-controls' in header
    assert 'ai.sessionGroups.noMatch' in listing
    assert 'ai.sessionGroups.ungrouped' in listing
    for dead in ('ai.date.today', 'ai.date.yesterday', 'ai.date.earlier'):
        assert dead not in listing, f'{dead} is the date grouping the folder list replaced'


def test_one_folder_dialog_serves_the_panel_and_a_row():
    dialog = (SRC / 'SessionFolderDialog.tsx').read_text(encoding='utf-8')
    picker = (SRC / 'WorkspacePicker.tsx').read_text(encoding='utf-8')
    listing = _listing()
    assert 'SessionFolderDialog' in picker and 'SessionFolderDialog' in listing
    assert '/workspace/browse' in dialog, 'the directory browser lives in the one dialog'
    assert '/workspace/browse' not in picker, 'the panel must not keep a second browser'
    assert 'conversationId={session.activeId}' in picker, 'the panel edits the open conversation'
    assert '/conversations/${encodeURIComponent(conversationId)}/workspace' in dialog


def test_a_list_refresh_cannot_resurrect_a_row():
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    assert 'refreshSeq' in session
    assert 'seq !== refreshSeq.current' in session
    assert 'mergeConversation' in session, 'a write answers its own row before the next refresh'
    # The write must also invalidate a refresh already in flight, or the older answer repaints the
    # row it just moved; a grep for the name alone would pass with that bug present.
    merge = session.split('const mergeConversation = useCallback(', 1)[1].split('}, [])', 1)[0]
    assert 'refreshSeq.current += 1' in merge, 'the optimistic row must drop an older refresh'
    created = session.split('const newConversationIn = useCallback(', 1)[1].split('[config.mode', 1)[0]
    assert 'refreshSeq.current += 1' in created, 'a new row must not be dropped by an older list read'


def test_the_cloud_verdict_is_the_servers():
    """A cloud host has no user machine; the folder doors must disappear, not fail on click."""
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    assert 'runtime?: { cloud?: boolean' in session
    assert 'cloud: Boolean(bootstrap?.runtime?.cloud)' in session
    for name in (
        'WorkspacePicker.tsx',
        'components/assistant-ui/elements/thread-list.aui.tsx',
        'components/assistant-ui/elements/thread-list-item-more.aui.tsx',
    ):
        source = (SRC / name).read_text(encoding='utf-8')
        assert 'session.cloud' in source, f'{name} must read the server verdict'
        assert 'workspace?.cloud' not in source, f'{name} reads a field the server never sends'


def test_mounting_an_artifact_group_moves_the_row_too():
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    mount = session.split('const mountGroup = useCallback(', 1)[1].split('[ensureConversation', 1)[0]
    assert 'mergeConversation(payload.conversation)' in mount


def test_the_dialog_reads_the_kind_the_server_classified():
    dialog = (SRC / 'SessionFolderDialog.tsx').read_text(encoding='utf-8')
    assert "current?.workspace_kind === 'auto'" in dialog
    assert 'current.label === conversationId' not in dialog, 'a second copy of the grouping rule'
    assert '&conversation_id=' in dialog, 'the walk starts where the chat already is, without its path'


def test_collapsed_groups_are_remembered_per_account():
    prefs = (SRC / 'prefs.ts').read_text(encoding='utf-8')
    listing = _listing()
    assert 'collapsedGroups' in prefs
    assert 'collapsedGroups(account)' in listing and 'saveCollapsedGroups' in listing


def test_the_new_words_exist_in_both_languages():
    catalogue = (ROOT / 'backend' / 'static' / 'js' / 'i18n' / 'ai.js').read_text(encoding='utf-8')
    for key in (
        'ai.sessionGroups.ungrouped',
        'ai.sessionGroups.moveTo',
        'ai.sessionGroups.current',
        'ai.sessionGroups.pending',
        'ai.sessionGroups.newHere',
        'ai.workspace.appliesToChat',
    ):
        assert catalogue.count(f"'{key}'") == 2, f'{key} needs both languages'


def test_a_folder_header_starts_a_chat_in_that_folder():
    """The folder is named by a chat already in it; the browser never holds the path."""
    listing = _listing()
    header = (SRC / 'SessionGroupHeader.tsx').read_text(encoding='utf-8')
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    assert 'ai.sessionGroups.newHere' in header
    assert 'session.newConversationIn(anchor)' in listing
    assert 'workspace_from' in session
    # Only a real folder offers it: the ungrouped bucket is not a folder to start in.
    assert 'isFolder && !cloud && anchor' in listing


def test_a_chat_can_be_dragged_onto_another_folder():
    listing = _listing()
    header = (SRC / 'SessionGroupHeader.tsx').read_text(encoding='utf-8')
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    assert 'SESSION_DRAG_TYPE' in listing and 'SESSION_DRAG_TYPE' in header
    assert 'setData(SESSION_DRAG_TYPE, threadId)' in listing, 'the row carries its id, nothing else'
    assert 'dataTransfer.getData(SESSION_DRAG_TYPE)' in header
    assert 'session.moveConversationTo(conversationId, anchor)' in listing
    assert 'from_conversation' in session, 'the server resolves the folder from the anchor chat'
    assert 'draggable' in listing


def test_a_folder_header_counts_the_cards_waiting_on_you():
    listing = _listing()
    header = (SRC / 'SessionGroupHeader.tsx').read_text(encoding='utf-8')
    assert 'session.otherPending' in listing and 'conversation_id' in listing
    assert 'pendingByConversation' in listing
    assert 'ai.sessionGroups.pending' in header
    assert 'pendingByConversation.get' in listing, 'the badge counts rows of this folder only'


def test_the_archived_panel_uses_the_same_folders():
    archived = (SRC / 'ArchivedSessions.tsx').read_text(encoding='utf-8')
    assert 'groupSessions(' in archived
    assert 'SessionGroupHeader' in archived
    assert 'confirmAction' in archived and 'ai.confirmDeleteConversation' in archived
