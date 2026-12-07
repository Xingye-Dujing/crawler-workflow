"""The operation registry over HTTP: one envelope, the same schemas, the same refusal codes.

`POST /api/operations/<group>/<verb>` is the third projection of the declaration MCP and the CLI
serve. These cases pin the properties a hosted client depends on: the catalogue and the 3.1
document come from the registry, an unknown id is refused by name, a domain refusal keeps its
status and code, and a body that is not an object is the standard 400.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.api


def test_the_catalogue_lists_the_operations_the_cli_prints(client):
    body = client.get('/api/operations').get_json()
    assert body['ok'] is True
    ids = {row['id'] for row in body['operations']}
    assert {'dataset.preview', 'workflow.validate', 'capability.list'} <= ids
    assert all(row['surface'] and row['annotations'] for row in body['operations'])


def test_the_openapi_document_is_a_31_document_with_the_operation_paths(client):
    body = client.get('/api/operations/openapi.json').get_json()
    assert body['openapi'] == '3.1.0'
    assert 'post' in body['paths']['/api/operations/dataset/preview']
    assert body['paths']['/api/operations/dataset/preview']['post']['requestBody']['content']['application/json'][
        'schema'
    ]['required'] == ['dataset_id']


def test_a_read_operation_answers_in_the_shared_envelope(client):
    body = client.post('/api/operations/capability/list', json={'kind': 'chart'}).get_json()
    assert body['ok'] is True
    assert body['result']['capabilities'], 'the chart manifests must come back from the live registry'


def test_an_unknown_operation_is_refused_by_name(client):
    refused = client.post('/api/operations/dataset/nope', json={})
    assert refused.status_code == 404
    assert refused.get_json()['error'] == {'code': 'operation.unknown', 'message': 'no operation dataset.nope'}


def test_a_domain_refusal_keeps_its_code_and_status(client):
    refused = client.post('/api/operations/dataset/preview', json={'dataset_id': 'no-such-dataset'})
    assert refused.status_code == 404
    body = refused.get_json()
    assert body['ok'] is False
    assert body['error']['code'] == 'dataset.unknown'
    assert 'no-such-dataset' in body['error']['message']


def test_the_panel_list_operation_refuses_an_unknown_host(client):
    """``cixi panel list --host bogus`` must not read as "no panels declared"."""
    refused = client.post('/api/operations/panel/list', json={'host': 'bogus'})
    assert refused.status_code == 400
    assert refused.get_json()['error']['code'] == 'panel.host'


def test_a_body_that_is_not_an_object_is_the_standard_400(client):
    refused = client.post('/api/operations/capability/list', json=[1, 2])
    assert refused.status_code == 400
    assert refused.get_json()['ok'] is False
