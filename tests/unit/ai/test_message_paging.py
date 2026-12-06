"""A transcript page is a cursor, not a count, and a page never splits one turn.

The panel opens a long conversation on its newest page and pages backwards. Two facts make that
safe: ``before_seq`` names the oldest row the reader holds, and the oldest picked row's turn is
completed downwards, so one turn never folds into two bubbles across a page boundary.
"""

import pytest
from ai_host.store import Store

pytestmark = pytest.mark.unit


def _store(tmp_path) -> tuple[Store, str]:
    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('default', title='long')
    return store, conversation['id']


def test_the_latest_page_and_the_page_before_it(tmp_path):
    store, conversation = _store(tmp_path)
    for index in range(5):
        turn = store.create_turn(f'turn-{index}', conversation, 'default')
        store.append_message(conversation, turn['id'], 'user', [{'type': 'text', 'text': str(index)}])

    latest = store.list_messages(conversation, limit=2)
    assert [row['blocks'][0]['text'] for row in latest] == ['3', '4']

    earlier = store.list_messages(conversation, limit=2, before_seq=latest[0]['seq'])
    assert [row['blocks'][0]['text'] for row in earlier] == ['1', '2']

    first = store.list_messages(conversation, limit=2, before_seq=earlier[0]['seq'])
    assert [row['blocks'][0]['text'] for row in first] == ['0']
    assert store.list_messages(conversation, limit=2, before_seq=first[0]['seq']) == []


def test_a_page_completes_the_turn_it_starts_in(tmp_path):
    """One turn's rows are contiguous; a page that starts mid-turn must not split the bubble."""
    store, conversation = _store(tmp_path)
    turn = store.create_turn('turn-1', conversation, 'default')
    store.append_message(conversation, turn['id'], 'user', [{'type': 'text', 'text': 'ask'}])
    store.append_message(conversation, turn['id'], 'assistant', [{'type': 'text', 'text': 'answer'}])
    later = store.create_turn('turn-2', conversation, 'default')
    store.append_message(conversation, later['id'], 'user', [{'type': 'text', 'text': 'next'}])

    # The newest two rows start at turn-1's assistant row, i.e. mid-turn.
    page = store.list_messages(conversation, limit=2)

    assert [row['role'] for row in page] == ['user', 'assistant', 'user'], 'the split turn was completed'
    assert page[0]['turn_id'] == page[1]['turn_id'] == 'turn-1'


def test_a_full_read_stays_in_transcript_order(tmp_path):
    store, conversation = _store(tmp_path)
    turn = store.create_turn('turn-1', conversation, 'default')
    for index in range(3):
        store.append_message(conversation, turn['id'], 'user', [{'type': 'text', 'text': str(index)}])

    rows = store.list_messages(conversation)

    assert [row['seq'] for row in rows] == sorted(row['seq'] for row in rows)
    assert [row['blocks'][0]['text'] for row in rows] == ['0', '1', '2']
