"""The panel host over HTTP: one boot map, one layout patch, one action door."""

from __future__ import annotations

import pytest
from panel_host import layout

pytestmark = pytest.mark.api


@pytest.fixture(autouse=True)
def clean_layout():
    layout.write('default', layout.defaults())
    yield
    layout.write('default', layout.defaults())


def test_the_island_reads_a_boot_map_for_the_workspace_profile(client):
    response = client.get('/api/panels')
    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()
    assert data['api'] == 1
    assert data['profile'] == 'workspace'
    assert [item['id'] for item in data['entries']][0] == 'chat'
    assert len(data['entries']) == 13
    assert data['rev']


def test_the_map_is_unchanged_until_the_layout_moves(client):
    first = client.get('/api/panels')
    etag = first.headers['ETag']
    again = client.get('/api/panels', headers={'If-None-Match': etag})
    assert again.status_code == 304
    client.patch('/api/panels/layout', json={'hidden': ['plugins']})
    moved = client.get('/api/panels', headers={'If-None-Match': etag})
    assert moved.status_code == 200
    assert moved.get_json()['rev'] != first.get_json()['rev']


def test_each_host_gets_its_own_view(client):
    classic = client.get('/api/panels?host=classic').get_json()
    assert [item['id'] for item in classic['entries']][0] == 'console'
    assert len(classic['entries']) == 11
    every = client.get('/api/panels?host=all').get_json()
    assert len(every['entries']) == 23
    assert client.get('/api/panels?host=bogus').status_code == 400


def test_the_all_view_is_translated_inside_the_catalog():
    """``panel.list(host='all')`` reaches ``catalog.boot`` directly; the sentinel must not be the
    route's private spelling (it once emptied the operation's answer while the HTTP route worked)."""
    from panel_host import catalog

    assert len(catalog.boot('default', 'all')['entries']) == 23
    assert catalog.boot('default', 'all')['entries'] == catalog.boot('default', '')['entries']


def test_a_hidden_panel_is_reported_disabled(client):
    client.patch('/api/panels/layout', json={'hidden': ['plugins']})
    data = client.get('/api/panels').get_json()
    entry = next(item for item in data['entries'] if item['id'] == 'plugins')
    assert entry['enabled'] is False
    assert entry['health'] == {'state': 'disabled'}


def test_a_layout_patch_answers_the_new_map(client):
    response = client.patch('/api/panels/layout', json={'hidden': ['plugins'], 'active': 'artifacts'})
    assert response.status_code == 200
    data = response.get_json()
    assert data['profile'] == 'workspace'
    assert data['active'] == 'artifacts'
    assert next(item for item in data['entries'] if item['id'] == 'plugins')['enabled'] is False


def test_an_invalid_layout_is_refused_by_name(client):
    response = client.patch('/api/panels/layout', json={'profile': 'nope'})
    assert response.status_code == 400
    assert response.get_json()['key'] == 'panel.layout'


def test_a_layout_storage_failure_answers_the_panel_envelope(client, monkeypatch):
    """A disk that refuses the write must not hand the panel an HTML 500 it cannot parse."""

    def refuse(_account, _patch):
        raise OSError('disk full')

    # The route calls `update`; `write` stays real so the fixture's own cleanup works.
    monkeypatch.setattr(layout, 'update', refuse)
    response = client.patch('/api/panels/layout', json={'hidden': ['plugins']})
    assert response.status_code == 500
    data = response.get_json()
    assert data['ok'] is False and data['key'] == 'panel.layoutUnwritable'
    assert 'disk full' in data['error']


def test_a_panel_refuses_an_operation_it_does_not_offer(client):
    response = client.post('/api/panels/chat/call', json={'operation': 'workflow.run'})
    assert response.status_code == 400
    data = response.get_json()
    assert data['key'] == 'panel.operationNotOffered'
    assert data['error'] != data['key'], 'a reader gets the sentence, never the raw catalogue key'
    assert 'workflow.run' in data['error'], 'the refused operation is named in the sentence'


def test_an_unknown_panel_is_a_named_not_found(client):
    response = client.post('/api/panels/nope/call', json={'operation': 'workflow.run'})
    assert response.status_code == 404
    data = response.get_json()
    assert data['key'] == 'panel.unknown'
    assert 'nope' in data['error'], 'the missing id is named in the sentence'


def test_the_profile_catalogue_answers(client):
    data = client.get('/api/panels/profiles').get_json()
    assert data['default'] == 'workspace'
    assert {row['id'] for row in data['profiles']} == {'workspace', 'research', 'focus', 'minimal'}


def test_a_client_panel_serves_its_browser_half(client):
    from pathlib import Path

    from runtime import paths

    from services import plugins

    root = Path(paths.scope().ai_plugins_dir)
    root.mkdir(parents=True, exist_ok=True)
    (root / 'route_board.js').write_text('export default function Board() { return null }\n', encoding='utf-8')
    pack = {
        'id': 'com.acme.route',
        'name': 'Route board',
        'version': '1.0.0',
        'kind': 'panel-pack',
        'api': 1,
        'permissions': ['read:project', 'code:execute'],
        'panels': [
            {
                'id': 'route_board',
                'title': 'Route board',
                'placement': {'host': 'island', 'region': 'main'},
                'renderer': 'client',
                'client': 'route_board.js',
                'permissions': ['read:project'],
            }
        ],
    }
    plugins.install('default', pack)
    try:
        answer = client.get('/api/panels/route_board/client.js')
        assert answer.status_code == 200
        assert answer.mimetype == 'application/javascript'
        assert b'export default' in answer.data
        # A panel with no client half has no browser module to serve.
        assert client.get('/api/panels/chat/client.js').status_code == 404
    finally:
        plugins.uninstall('default', 'com.acme.route')
