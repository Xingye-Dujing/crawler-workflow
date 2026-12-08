"""The browser's copy of a conversation: a folder label and a kind, never a server path."""

from __future__ import annotations

import pytest
from ai_host.conversation_view import public_conversation, workspace_kind

pytestmark = pytest.mark.unit


def test_the_conversations_own_sandbox_is_not_a_project_group():
    """ensure_default labels a chat's private folder with its id; that is not a sidebar group."""
    assert workspace_kind({'id': 'conv_1', 'workspace_label': 'conv_1', 'workspace_group': ''}) == 'auto'


def test_a_chosen_folder_and_an_artifact_group_keep_their_own_kind():
    assert workspace_kind({'id': 'conv_1', 'workspace_label': 'papers'}) == 'folder'
    assert workspace_kind({'id': 'conv_1', 'workspace_label': '报告', 'workspace_group': 'grp_1'}) == 'group'


def test_no_folder_is_no_group():
    assert workspace_kind({'id': 'conv_1'}) == ''
    assert workspace_kind({'id': 'conv_1', 'workspace_label': '  '}) == ''


def test_the_public_row_names_the_group_but_never_the_path():
    row = {'id': 'conv_1', 'title': 'x', 'workspace_dir': '/home/someone/secret', 'workspace_label': 'papers'}
    clean = public_conversation(row)
    assert clean['workspace_kind'] == 'folder'
    assert clean['workspace_label'] == 'papers'
    assert 'workspace_dir' not in clean
    assert '/home/someone/secret' not in str(clean)
