"""The browser's screenshot route: one account's picture, served to that account only.

The file itself is written by the shot store; what this case proves is the door — a valid id answers
a PNG, a malformed or missing id answers the panel's JSON envelope, and a path that tries to leave the
shots directory never reaches the filesystem.
"""

from __future__ import annotations

import struct
import zlib

import pytest

pytestmark = pytest.mark.api


def _png() -> bytes:
    body = struct.pack('>IIBBBBB', 32, 16, 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + body + struct.pack('>I', zlib.crc32(b'IHDR' + body))


def test_a_saved_shot_answers_a_png(client):
    from services.browser import shots

    shot = shots.save(_png(), '')
    response = client.get(f'/api/ai/ws/browser/shots/{shot["id"]}')
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.mimetype == 'image/png'
    assert response.data.startswith(b'\x89PNG')


def test_a_missing_or_malformed_id_answers_the_json_envelope(client):
    for shot_id in ('shot_000000000000', 'not-a-shot'):
        response = client.get(f'/api/ai/ws/browser/shots/{shot_id}')
        assert response.status_code == 404, shot_id
        payload = response.get_json()
        assert payload['ok'] is False
        assert payload['key'].startswith('ai.browserShot')


def test_a_path_that_tries_to_leave_the_shots_directory_is_not_a_route(client):
    """The converter refuses a slash, so the store is never asked to resolve a traversal."""
    response = client.get('/api/ai/ws/browser/shots/..%2F..%2Fetc%2Fpasswd')
    assert response.status_code == 404
