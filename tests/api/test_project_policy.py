"""The panel's boundary editor calls the same operations as the CLI, not a second validator.

`/api/projects/policy` is a thin door onto `project.policy` / `project.policy_write`: the legal group
vocabulary, the refusal for a typo and the write itself stay in one declaration (ADR-009), and the
owner's own panel is never limited by the boundary it edits.
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.api


def _open_project(client, tmp_path):
    root = tmp_path / 'paper'
    root.mkdir()
    created = client.post('/api/projects/init', json={'root': str(root), 'name': 'paper'})
    assert created.status_code == 200, created.get_data(as_text=True)
    opened = client.post('/api/projects/open', json={'root': str(root)})
    assert opened.get_json()['ok'] is True
    return root


def test_the_boundary_round_trips_through_the_project_file(client, tmp_path):
    root = _open_project(client, tmp_path)
    current = client.get('/api/projects/policy').get_json()
    assert current['ok'] is True and current['active'] is True, current
    assert current['allowed_groups'] == [], 'a fresh project is unrestricted'
    assert 'dataset' in current['groups'], 'the vocabulary is the operation registry’s groups'

    saved = client.post('/api/projects/policy', json={'allowed_groups': ['dataset']}).get_json()
    assert saved['ok'] is True and saved['allowed_groups'] == ['dataset']
    meta = json.loads((root / '.cixi' / 'project.json').read_text(encoding='utf-8'))
    assert meta['agents']['allowed_groups'] == ['dataset']

    cleared = client.post('/api/projects/policy', json={'allowed_groups': []}).get_json()
    assert cleared['ok'] is True and cleared['allowed_groups'] == []
    client.post('/api/projects/close')


def test_a_typo_in_a_group_is_refused_by_name(client, tmp_path):
    _open_project(client, tmp_path)
    refused = client.post('/api/projects/policy', json={'allowed_groups': ['dataset', 'no.such.group']})
    assert refused.status_code == 400
    body = refused.get_json()
    assert body['ok'] is False and body['key'] == 'project.groupUnknown'
    assert 'no.such.group' in body['error']
    client.post('/api/projects/close')


def test_no_open_project_answers_unrestricted_instead_of_erroring(client):
    client.post('/api/projects/close')
    answer = client.get('/api/projects/policy').get_json()
    assert answer['ok'] is True and answer['active'] is False
    assert answer['allowed_groups'] == [] and answer['groups']
