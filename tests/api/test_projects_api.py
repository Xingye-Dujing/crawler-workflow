"""Opening a project moves the canvas's own save/load routes; no second file API is needed."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.api

WORKFLOW = {'nodes': [{'id': 'n1', 'type': 'name', 'params': {'workflow_name': 'demo'}}], 'connections': []}


def test_open_switches_the_canvas_routes_and_close_restores_them(client, tmp_path):
    from services.projects.store import unbind

    try:
        created = client.post('/api/projects/init', json={'root': str(tmp_path), 'name': 'paper'})
        assert created.status_code == 200, created.get_data(as_text=True)
        opened = client.post('/api/projects/open', json={'root': str(tmp_path)})
        assert opened.status_code == 200
        assert opened.get_json()['active'] is True

        saved = client.post('/api/workflow/save', json={'name': 'demo', 'workflow': WORKFLOW})
        assert saved.status_code == 200, saved.get_data(as_text=True)
        assert (tmp_path / '.cixi' / 'workflows' / 'demo.json').is_file()

        listed = client.get('/api/workflow/list').get_json()
        assert 'demo' in {row['name'] if isinstance(row, dict) else row for row in listed['workflows']}
        status = client.get('/api/projects/status').get_json()
        assert status['active'] is True and status['workflows'] == 1

        assert client.post('/api/projects/close').get_json()['active'] is False
        after = client.get('/api/workflow/list').get_json()
        names = {row['name'] if isinstance(row, dict) else row for row in after['workflows']}
        assert 'demo' not in names
    finally:
        unbind()


def test_open_refuses_a_directory_that_is_not_a_project(client, tmp_path):
    response = client.post('/api/projects/open', json={'root': str(tmp_path)})
    assert response.status_code == 404
    assert response.get_json()['key'] == 'project.unknown'


def test_status_without_a_project_is_inactive(client):
    from services.projects.store import unbind

    unbind()
    assert client.get('/api/projects/status').get_json() == {'ok': True, 'active': False}
