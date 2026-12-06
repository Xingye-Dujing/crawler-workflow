"""The canvas record the assistant reads: identity plus the four states it must tell apart."""

from __future__ import annotations

import json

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


def _page(**changes):
    payload = {'file': '甲流程', 'draft': {'nodes': []}, 'client': 'front', 'focused': True, 'nodes': 1}
    payload.update(changes)
    return payload


def _record_path(tmp_path, monkeypatch, service):
    monkeypatch.setattr(service, '_file', lambda: str(tmp_path / 'active.json'))
    return tmp_path / 'active.json'


def test_a_background_page_reports_but_never_steals_the_record(tmp_path, monkeypatch):
    """Several windows share this file. The focused one is the canvas the user is looking at; the
    other one's report is only "another canvas is open" — it used to overwrite the record every 30
    seconds, so the assistant described an empty canvas while a workflow was open on screen."""
    from services import active_workflow

    _record_path(tmp_path, monkeypatch, active_workflow)
    active_workflow.save(_page(file='甲流程'))
    active_workflow.save(_page(file='乙流程', client='back', focused=False, nodes=13))
    record = active_workflow.read()
    assert record['file'] == '甲流程' and record['state'] == 'opened'
    assert record['others'] == [{'file': '乙流程', 'name': '', 'state': 'opened', 'dirty': False, 'nodes': 13}]


def test_a_blank_second_window_is_not_announced(tmp_path, monkeypatch):
    from services import active_workflow

    _record_path(tmp_path, monkeypatch, active_workflow)
    active_workflow.save(_page(file='甲流程'))
    active_workflow.save(_page(file='', client='back', focused=False, nodes=0, dirty=False))
    assert 'others' not in active_workflow.read()


def test_the_owner_keeps_its_canvas_fresh_while_unfocused(tmp_path, monkeypatch):
    """Losing focus is not leaving the page: the same window may keep reporting (a save, a tick)
    and the record must follow it, or the assistant would read a canvas that moved on."""
    from services import active_workflow

    _record_path(tmp_path, monkeypatch, active_workflow)
    active_workflow.save(_page(file='甲流程'))
    active_workflow.save(_page(file='乙流程', focused=False, dirty=True))
    record = active_workflow.read()
    assert record['file'] == '乙流程' and record['state'] == 'edited'
    assert 'others' not in record


def test_a_newly_focused_page_claims_and_names_the_other_window(tmp_path, monkeypatch):
    from services import active_workflow

    _record_path(tmp_path, monkeypatch, active_workflow)
    active_workflow.save(_page(file='甲流程'))
    active_workflow.save(_page(file='乙流程', client='other', focused=True, nodes=13))
    record = active_workflow.read()
    assert record['file'] == '乙流程' and record['nodes'] == 13
    assert [row['file'] for row in record['others']] == ['甲流程']


def test_a_silent_page_stops_counting_as_another_window(tmp_path, monkeypatch):
    from services import active_workflow

    path = _record_path(tmp_path, monkeypatch, active_workflow)
    active_workflow.save(_page(file='甲流程'))
    active_workflow.save(_page(file='乙流程', client='back', focused=False))
    data = path.read_text(encoding='utf-8')
    store = json.loads(data)
    store['clients']['back']['reported_at'] -= active_workflow.CLIENT_TTL + 1
    path.write_text(json.dumps(store), encoding='utf-8')
    assert 'others' not in active_workflow.read()


def test_an_unfocused_page_may_take_a_record_its_owner_abandoned(tmp_path, monkeypatch):
    """The tab that owned the record was closed; the only page left must still be described."""
    from services import active_workflow

    path = _record_path(tmp_path, monkeypatch, active_workflow)
    active_workflow.save(_page(file='甲流程'))
    store = json.loads(path.read_text(encoding='utf-8'))
    store['active']['reported_at'] -= active_workflow.CLIENT_TTL + 1
    path.write_text(json.dumps(store), encoding='utf-8')
    active_workflow.save(_page(file='乙流程', client='back', focused=False))
    assert active_workflow.read()['file'] == '乙流程'


def test_an_old_page_without_client_or_focus_still_claims(tmp_path, monkeypatch):
    """A build older than the client field cannot say whether it is focused. It keeps the record
    while no newer page owns one, so a tab that has not been refreshed yet still answers."""
    from services import active_workflow

    _record_path(tmp_path, monkeypatch, active_workflow)
    active_workflow.save({'file': '旧页面', 'draft': {'nodes': []}})
    assert active_workflow.read()['file'] == '旧页面'


def test_an_old_page_never_steals_from_a_newer_page(tmp_path, monkeypatch):
    from services import active_workflow

    _record_path(tmp_path, monkeypatch, active_workflow)
    active_workflow.save(_page(file='甲流程', client='front', focused=True))
    active_workflow.save({'file': '旧页面', 'draft': {'nodes': []}})
    record = active_workflow.read()
    assert record['file'] == '甲流程'
    assert [row['file'] for row in record['others']] == ['旧页面']


def test_a_flat_record_written_before_pages_were_tracked_is_still_the_canvas(tmp_path, monkeypatch):
    from services import active_workflow

    path = _record_path(tmp_path, monkeypatch, active_workflow)
    path.write_text(json.dumps({'file': '旧文件', 'dirty': False, 'draft': {'nodes': []}}), encoding='utf-8')
    assert active_workflow.read()['file'] == '旧文件'
