"""A reattached turn is served in the panel's own wire names, exactly like a live send.

The turn event log is the engine's canonical shape (``tool``/``call_id``); ``/chat`` maps it at
the host edge, and ``/turns/<id>/events`` must map it too. When it did not, a browser that reloaded
mid-turn replayed a ``tool_start`` the reducer could not recognise, then dropped the ``artifact``
event because no ``present_artifact`` block existed: the structured card was gone until the
settled transcript was loaded again.
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.api

TURN = 'turn_reattach_artifact'


def _seed_turn() -> None:
    from ai_host.manager import WorkspaceManager

    store = WorkspaceManager().workspace('default').store
    conversation = store.create_conversation('default', title='reattach')
    store.create_turn(TURN, conversation['id'], 'default')
    store.append_turn_event(
        TURN,
        {
            'type': 'tool_start',
            'call_id': 'call_art_1',
            'tool': 'present_artifact',
            'arguments': {
                'kind': 'ui_block',
                'payload': {'block': {'type': 'Card', 'title': '卡片'}},
            },
        },
    )
    store.append_turn_event(
        TURN,
        {
            'type': 'artifact',
            'artifact': {
                'id': 'art_1',
                'kind': 'ui_block',
                'payload': {'block': {'type': 'Card', 'title': '卡片'}},
            },
        },
    )
    store.append_turn_event(TURN, {'type': 'done'})


def test_the_reattach_route_serves_the_panel_names_a_live_send_uses(client):
    _seed_turn()

    payload = client.get(f'/api/ai/ws/turns/{TURN}/events?stream=0').get_json()
    events = payload['events']
    started = next(event for event in events if event['type'] == 'tool_start')
    assert started['id'] == 'call_art_1'
    assert started['name'] == 'present_artifact'
    assert started['arguments']['kind'] == 'ui_block'
    artifact = next(event for event in events if event['type'] == 'artifact')
    assert artifact['artifact']['kind'] == 'ui_block'

    stream = client.get(f'/api/ai/ws/turns/{TURN}/events')
    assert stream.mimetype == 'text/event-stream'
    body = stream.get_data(as_text=True)
    frames = [json.loads(line[len('data: ') :]) for line in body.splitlines() if line.startswith('data: ')]
    streamed = next(event for event in frames if event['type'] == 'tool_start')
    assert streamed['id'] == 'call_art_1'
    assert streamed['name'] == 'present_artifact'
    assert any(event['type'] == 'artifact' for event in frames)
