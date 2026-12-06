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


def test_a_ui_block_artifact_is_drawn_in_the_static_page(client):
    from ai_host.manager import WorkspaceManager

    workspace = WorkspaceManager().workspace('default')
    conversation = workspace.store.create_conversation('default', title='结构化结果')
    turn = workspace.store.create_turn(f'{conversation["id"]}-turn-1', conversation['id'], 'default')
    workspace.store.append_message(
        conversation['id'],
        turn['id'],
        'assistant',
        [
            {'type': 'text', 'text': '结果如下'},
            {
                'type': 'tool_use',
                'name': 'present_artifact',
                'input': {
                    'kind': 'ui_block',
                    'summary': '检索结果',
                    'payload': {
                        'block': {
                            'type': 'Stack',
                            'children': [
                                {'type': 'Table', 'columns': ['组', '均值'], 'rows': [['A', 1.2]]},
                                {
                                    'type': 'Card',
                                    'title': '摘要',
                                    'children': [{'type': 'Text', 'text': '<b>差异显著</b>'}],
                                },
                            ],
                        }
                    },
                },
            },
        ],
    )

    page = client.get(f'/api/ai/ws/conversations/{conversation["id"]}/export?format=html').get_data(as_text=True)

    assert '<table class="blk-table">' in page
    assert '<th>组</th>' in page and '<td>A</td>' in page and '<td>1.2</td>' in page
    assert '<section class="blk-card">' in page and '摘要' in page
    assert '&lt;b&gt;差异显著&lt;/b&gt;' in page
    assert 'tool_use · present_artifact' not in page
