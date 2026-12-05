"""Monitors: arm/list/stop and the delivery queue, with the product's own public shapes."""

from __future__ import annotations

import pytest
from ai_host.harness.errors import HarnessError
from ai_host.harness.monitors import Monitors
from ai_host.store import Store

pytestmark = pytest.mark.unit


@pytest.fixture
def monitor(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('a1', '监控')
    return Monitors(store, 'a1'), store, conversation['id']


def test_a_monitor_arms_lists_and_stops(monitor):
    runner, _store, conversation_id = monitor
    row = runner.arm(conversation_id, {'subject': '*', 'events': ['finished', 'failed'], 'min_rows': 10})
    assert row['status'] == 'active'

    listed = runner.list('')
    assert [item['id'] for item in listed] == [row['id']]
    assert runner.public(listed[0])['status'] == 'armed'
    assert runner.public(listed[0])['spec']['min_rows'] == 10

    assert runner.stop('a1', row['id']) is True
    assert runner.list('') == []


def test_a_monitor_needs_a_subject(monitor):
    runner, _store, conversation_id = monitor
    with pytest.raises(HarnessError) as refused:
        runner.arm(conversation_id, {'events': ['finished']})
    assert refused.value.key == 'monitor.noSubject'


def test_the_delivery_queue_is_readable_and_ackable(monitor):
    runner, store, conversation_id = monitor
    row = runner.arm(conversation_id, {'subject': '*', 'events': ['finished']})
    delivery = store.add_delivery('a1', row['id'], {'kind': 'monitor', 'event': 'finished', 'subject': 'run_1'})

    pending = runner.pending('a1')
    assert [item['id'] for item in pending] == [delivery['id']]
    assert runner.delivery(pending[0], row)['payload']['run_id'] == 'run_1'
    assert runner.ack('a1', delivery['id']) is True
    assert runner.pending('a1') == []


def test_the_delivery_carries_the_monitor_auto_flag():
    """A poller must know whether to start a turn without a second round trip."""
    from ai.monitors import public_delivery

    row = {'id': 'd1', 'monitor_id': 'm1', 'payload': {'event': 'run.finished'}, 'ack': False, 'created_at': ''}
    monitor = {'conversation_id': 'c1', 'conditions': {'auto_analyze': True}}
    public = public_delivery(row, monitor)
    assert public['auto_analyze'] is True
    assert public['conversation_id'] == 'c1'
