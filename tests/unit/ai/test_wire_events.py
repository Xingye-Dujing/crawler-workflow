"""The panel wire names: a failed tool must stay failed when it reaches the card."""

from __future__ import annotations

import pytest
from ai_host.wire import legacy_events

pytestmark = pytest.mark.unit


def _result(**event):
    return next(legacy_events([{'type': 'tool_result', 'call_id': 'call-1', **event}]))


def test_a_harness_failure_is_not_flipped_to_success():
    event = _result(ok=False, content='column px is not in this table')
    assert event['ok'] is False
    assert event['error'] == 'column px is not in this table'
    assert 'result' not in event


def test_an_older_is_error_event_is_still_read():
    event = _result(is_error=True, content='boom')
    assert event['ok'] is False
    assert event['error'] == 'boom'


def test_a_successful_result_keeps_its_content():
    event = _result(ok=True, content={'rows': 3})
    assert event['ok'] is True
    assert event['result'] == {'rows': 3}
    assert 'error' not in event
