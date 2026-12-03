"""MCP over HTTP: one JSON-RPC endpoint for an external client (an editor, a ChatGPT connector).

The stdio entry point is ``tools/mcp_server.py``. This blueprint exists because a hosted client
cannot start a local process: it POSTs JSON-RPC frames to ``/api/mcp`` and reads the JSON answers.
The handler, the tool list and the execution path are ``services.mcp``'s, so both transports see
one surface.
"""

from __future__ import annotations

from flask import Blueprint, jsonify

from api.http import _bad_body, _json_body
from services import mcp

bp = Blueprint('mcp', __name__)


@bp.post('/api/mcp')
def rpc():
    """One JSON-RPC object in, one JSON-RPC answer out (MCP's HTTP transport).

    JSON-RPC also defines a batch (a list); this surface accepts the single-object form every MCP
    client sends, and a non-object body is the same named 400 every other route answers.
    """
    payload = _json_body()
    if payload is None:
        return _bad_body()
    answer = mcp.handle(payload)
    if answer is None:
        return ('', 202)
    return jsonify(answer)
