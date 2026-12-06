"""A long transcript is read newest-first, one page at a time, through the real app."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.api


def _seed(conversation: str, count: int) -> None:
    from ai_host.manager import WorkspaceManager

    store = WorkspaceManager().workspace('default').store
    for index in range(count):
        turn = store.create_turn(f'{conversation}-turn-{index}', conversation, 'default')
        store.append_message(conversation, turn['id'], 'user', [{'type': 'text', 'text': str(index)}])


def test_the_newest_page_and_the_page_before_it(client):
    created = client.post('/api/ai/ws/conversations', json={'title': 'long'})
    conversation = created.get_json()['conversation']['id']
    _seed(conversation, 5)

    latest = client.get(f'/api/ai/ws/conversations/{conversation}?limit=2').get_json()
    assert [row['blocks'][0]['text'] for row in latest['messages']] == ['3', '4']
    assert latest['has_earlier'] is True

    earlier = client.get(
        f'/api/ai/ws/conversations/{conversation}?limit=2&before={latest["messages"][0]["seq"]}'
    ).get_json()
    assert [row['blocks'][0]['text'] for row in earlier['messages']] == ['1', '2']
    assert earlier['has_earlier'] is True

    first = client.get(
        f'/api/ai/ws/conversations/{conversation}?limit=2&before={earlier["messages"][0]["seq"]}'
    ).get_json()
    assert [row['blocks'][0]['text'] for row in first['messages']] == ['0']
    assert first['has_earlier'] is False


def test_a_read_without_a_limit_returns_the_whole_transcript(client):
    created = client.post('/api/ai/ws/conversations', json={'title': 'all'})
    conversation = created.get_json()['conversation']['id']
    _seed(conversation, 3)

    payload = client.get(f'/api/ai/ws/conversations/{conversation}').get_json()

    assert [row['blocks'][0]['text'] for row in payload['messages']] == ['0', '1', '2']
    assert payload['has_earlier'] is False
