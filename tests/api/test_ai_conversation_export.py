"""The export route serves a static page as ``text/html``; JSON stays the default envelope."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.api


def _seed(title: str) -> str:
    from ai_host.manager import WorkspaceManager

    workspace = WorkspaceManager().workspace('default')
    conversation = workspace.store.create_conversation('default', title=title)
    turn = workspace.store.create_turn(f'{conversation["id"]}-turn-1', conversation['id'], 'default')
    workspace.store.append_message(conversation['id'], turn['id'], 'user', [{'type': 'text', 'text': '导出我'}])
    return conversation['id']


def test_the_html_format_answers_a_page_the_browser_can_open(client):
    conversation = _seed('导出的会话')

    response = client.get(f'/api/ai/ws/conversations/{conversation}/export?format=html')

    assert response.status_code == 200
    assert response.mimetype == 'text/html'
    page = response.get_data(as_text=True)
    assert '<h1>导出的会话</h1>' in page
    assert '导出我' in page


def test_the_default_format_is_still_the_json_envelope(client):
    conversation = _seed('json')

    payload = client.get(f'/api/ai/ws/conversations/{conversation}/export').get_json()

    assert payload['ok'] is True
    assert conversation in payload['data'], 'the JSON body is still the serialised conversation'
