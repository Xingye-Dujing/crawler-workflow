"""The two HTTP shapes MCP clients ask for, and the one they must be refused.

The same JSON-RPC handler answers a plain JSON body and a single SSE frame; a GET asking for a
server-initiated stream is refused with 405 + Allow, which is what the spec tells a client to fall
back from. These cases pin the transport only — the tool surface itself is covered by the MCP and
canvas suites.
"""

import json

import pytest
from flask import Flask

pytestmark = pytest.mark.api


@pytest.fixture
def client():
    from api.mcp import bp

    app = Flask(__name__)
    app.register_blueprint(bp)
    return app.test_client()


def _initialize():
    return {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}}


def test_a_plain_post_answers_json_and_mints_a_session(client):
    response = client.post('/api/mcp', json=_initialize())
    assert response.status_code == 200
    assert response.get_json()['result']['serverInfo']['name'] == 'caixihui'
    assert response.headers.get('Mcp-Session-Id')


def test_a_streamable_http_client_gets_one_sse_frame(client):
    response = client.post('/api/mcp', json=_initialize(), headers={'Accept': 'text/event-stream'})
    assert response.status_code == 200
    assert response.mimetype == 'text/event-stream'
    body = response.get_data(as_text=True)
    assert body.startswith('event: message\n')
    frame = json.loads(body.split('data: ', 1)[1].strip())
    assert frame['result']['protocolVersion'] == '2025-06-18'


def test_a_session_id_is_echoed_not_reinvented(client):
    response = client.post(
        '/api/mcp', json={'jsonrpc': '2.0', 'id': 2, 'method': 'ping'}, headers={'Mcp-Session-Id': 'abc'}
    )
    assert response.headers.get('Mcp-Session-Id') == 'abc'


def test_a_get_is_refused_with_allow_post(client):
    response = client.get('/api/mcp')
    assert response.status_code == 405
    assert response.headers.get('Allow') == 'POST'


def test_a_notification_is_accepted_without_a_body(client):
    response = client.post('/api/mcp', json={'jsonrpc': '2.0', 'method': 'notifications/initialized'})
    assert response.status_code == 202
    assert response.get_data() == b''


def test_a_configured_token_is_required(client, monkeypatch):
    monkeypatch.setenv('CIXI_MCP_TOKEN', 's3cret')
    refused = client.post('/api/mcp', json=_initialize())
    assert refused.status_code == 401
    assert refused.headers.get('WWW-Authenticate') == 'Bearer'
    allowed = client.post('/api/mcp', json=_initialize(), headers={'Authorization': 'Bearer s3cret'})
    assert allowed.status_code == 200
