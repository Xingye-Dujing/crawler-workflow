"""The canvas record the assistant reads: identity plus the four states it must tell apart."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_the_four_canvas_states_are_derived_from_file_and_dirty(tmp_path, monkeypatch):
    from services import active_workflow

    monkeypatch.setattr(active_workflow, '_file', lambda: str(tmp_path / 'active.json'))
    cases = [
        ({}, 'new'),
        ({'dirty': True, 'nodes': 1}, 'unsaved'),
        ({'file': '甲流程'}, 'opened'),
        ({'file': '甲流程', 'dirty': True, 'nodes': 1}, 'edited'),
    ]
    for payload, state in cases:
        saved = active_workflow.save(dict(payload, draft={'nodes': []}))
        assert saved['state'] == state, payload
        assert active_workflow.read()['state'] == state
