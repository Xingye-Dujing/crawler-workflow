"""The viewer's byte door: a signed handle, never a path; bounded text; Range for a PDF reader."""

from __future__ import annotations

import contextlib
import os

import pytest
from runtime import paths

from services import documents
from services.exports.groups import MANUAL_GROUP

pytestmark = pytest.mark.api


@pytest.fixture
def exported():
    directory = os.path.join(paths.active().export_dir, MANUAL_GROUP)
    os.makedirs(directory, exist_ok=True)
    target = os.path.join(directory, 'note.md')
    with open(target, 'w', encoding='utf-8') as handle:
        handle.write('# 标题\n\n正文第一段。\n')
    yield 'note.md'
    with contextlib.suppress(OSError):
        os.remove(target)


def _handle(name: str = 'note.md', group: str = MANUAL_GROUP) -> str:
    return documents.mint('exports', g=group, n=name)


def test_meta_names_the_file_without_exposing_a_path(client, exported):
    response = client.get(f'/api/documents/{_handle()}/meta')
    assert response.status_code == 200
    body = response.get_json()
    assert body['name'] == 'note.md'
    assert body['kind'] == 'markdown'
    assert body['viewable'] is True
    assert body['group'] == MANUAL_GROUP
    assert 'path' not in body


def test_the_bytes_are_served_with_the_document_type(client, exported):
    response = client.get(f'/api/documents/{_handle()}')
    assert response.status_code == 200
    assert response.mimetype == 'text/markdown'
    assert '正文第一段' in response.get_data(as_text=True)


def test_range_requests_are_answered_for_a_large_file(client, exported):
    response = client.get(f'/api/documents/{_handle()}', headers={'Range': 'bytes=0-3'})
    assert response.status_code == 206
    assert response.headers.get('Content-Range', '').startswith('bytes 0-3/')


def test_a_tampered_handle_is_refused_by_name(client, exported):
    handle = _handle()
    response = client.get(f'/api/documents/{handle[:-1]}x/meta')
    assert response.status_code == 400
    assert response.get_json()['key'] == 'document.badHandle'


def test_a_signed_but_escaping_name_is_still_a_not_found(client, exported):
    response = client.get(f'/api/documents/{documents.mint("exports", g=MANUAL_GROUP, n="../escape.md")}/meta')
    assert response.status_code == 404
    assert response.get_json()['key'] == 'document.notFound'


def test_the_text_route_returns_a_bounded_extraction(client, exported):
    response = client.get(f'/api/documents/{_handle()}/text')
    assert response.status_code == 200
    body = response.get_json()
    assert '正文第一段' in body['text']
    assert body['truncated'] is False


def test_the_export_tree_offers_a_handle_for_every_file(client, exported):
    tree = client.get('/api/exports/tree').get_json()
    group = next(row for row in tree['groups'] if row['id'] == MANUAL_GROUP)
    file = next(row for row in group['files'] if row['name'] == 'note.md')
    assert file['handle']
    meta = client.get(f'/api/documents/{file["handle"]}/meta').get_json()
    assert meta['name'] == 'note.md'
