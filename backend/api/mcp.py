"""MCP over HTTP: one JSON-RPC endpoint for an external client (an editor, a ChatGPT connector, OpenBot).

The stdio entry point is ``tools/mcp_server.py``. This blueprint exists because a hosted client
cannot start a local process: it POSTs JSON-RPC frames to ``/api/mcp`` and reads the answers. The
handler, the tool list and the execution path are ``services.mcp``'s, so both transports see one
surface.

Two response shapes are served from the same handler because MCP clients disagree about transport:
a plain ``application/json`` body (the simple HTTP transport) and a single ``text/event-stream``
frame (the Streamable HTTP transport). A GET asks for a server-initiated stream, which this server
does not offer; the spec's answer is 405 with ``Allow: POST``, and clients fall back to POST.
"""

from __future__ import annotations

import json
import uuid

from flask import Blueprint, Response, jsonify, request

from api.http import _bad_body, _json_body, external_token_ok, refuse_unauthorized
from services import mcp

bp = Blueprint('mcp', __name__)

SESSION_HEADER = 'Mcp-Session-Id'


def _wants_stream() -> bool:
    return 'text/event-stream' in str(request.headers.get('Accept') or '')


@bp.post('/api/mcp')
def rpc():
    """One JSON-RPC object in, one JSON-RPC answer out (MCP's HTTP transport).

    JSON-RPC also defines a batch (a list); this surface accepts the single-object form every MCP
    client sends, and a non-object body is the same named 400 every other route answers.
    """
    if not external_token_ok():
        return refuse_unauthorized()
    payload = _json_body()
    if payload is None:
        return _bad_body()
    answer = mcp.handle(
        payload,
        turn=str(request.headers.get('X-Cixi-Turn') or ''),
        profile=str(request.headers.get('X-Cixi-Profile') or ''),
    )
    if answer is None:
        return ('', 202)
    if _wants_stream():
        frame = json.dumps(answer, ensure_ascii=False, default=str)
        response = Response(f'event: message\ndata: {frame}\n\n', mimetype='text/event-stream')
        response.headers['Cache-Control'] = 'no-cache'
    else:
        response = jsonify(answer)
    # A session id belongs to the client's session, not to this request: echo the one it sent, and
    # mint exactly one at initialize. A fresh id on every answer would tell the client its session
    # changed after each call.
    session = request.headers.get(SESSION_HEADER) or ''
    if not session and isinstance(payload, dict) and payload.get('method') == 'initialize':
        session = uuid.uuid4().hex
    if session:
        response.headers[SESSION_HEADER] = session
    return response


@bp.get('/api/mcp')
def no_server_stream():
    if not external_token_ok():
        return refuse_unauthorized()
    response = Response('', status=405, mimetype='text/plain')
    response.headers['Allow'] = 'POST'
    return response
