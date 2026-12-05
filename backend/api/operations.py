"""The operation registry over HTTP: one route per operation, generated from the same declaration.

MCP is the host-native surface and the CLI is the local one; this is the third projection, for a
client that speaks neither — a GPT Action, an internal script, a tunnel. ``GET /api/operations``
lists the catalogue, ``GET /api/operations/openapi.json`` serves the 3.1 document an HTTP client
imports, and ``POST /api/operations/<group>/<verb>`` runs one operation through the registry with
the SAME argument schema, annotations, approval gate and refusal codes the other two surfaces use.

The envelope is deliberately one shape: ``{"ok": true, "result": …}`` or
``{"ok": false, "error": {"code", "message"}}``. A refusal keeps its status (400/403/404/409), so a
client can branch on the class of failure without reading the sentence.

Auth is the app's own: the login gate and project origin guard run before this blueprint, and an
optional ``CIXI_MCP_TOKEN`` closes the port to non-browser clients, exactly as ``/api/mcp`` does.
"""

from __future__ import annotations

from capabilities_kernel import operations
from capabilities_kernel.operations import OperationError
from flask import Blueprint, jsonify, request

from api.http import _bad_body, _json_body, external_token_ok, refuse_unauthorized

bp = Blueprint('operations', __name__)


def _registry():
    """The registry, registered lazily: importing it pulls the assistant's tool modules."""
    from surfaces import register_all

    register_all()
    return operations


def _caller() -> dict:
    """The context an operation receives: this caller's identity and the bound account."""
    account = request.environ.get('cixi_account')
    return {
        'caller': 'http',
        'account': str(getattr(account, 'user_id', '') or 'default'),
        'conversation_id': '',
        'turn_id': '',
        'provider_id': '',
        'cancel_event': None,
    }


@bp.get('/api/operations')
def catalog():
    """The catalogue ``cixi ops`` prints, for a client that cannot start the CLI."""
    if not external_token_ok():
        return refuse_unauthorized()
    return jsonify({'ok': True, 'operations': _registry().public_catalog()})


@bp.get('/api/operations/openapi.json')
def openapi_document():
    """The 3.1 document, rendered from the registry (never a committed copy that can go stale)."""
    if not external_token_ok():
        return refuse_unauthorized()
    from surfaces import spec

    _registry()
    return jsonify(spec.openapi())


@bp.post('/api/operations/<group>/<verb>')
def call(group: str, verb: str):
    """Run one operation; an unknown id, a boundary or a missing grant is a named refusal."""
    if not external_token_ok():
        return refuse_unauthorized()
    args = _json_body()
    if args is None:
        return _bad_body()
    registry = _registry()
    operation = registry.get(f'{group}.{verb}')
    if operation is None or 'openapi' not in operation.surface:
        return jsonify(
            {'ok': False, 'error': {'code': 'operation.unknown', 'message': f'no operation {group}.{verb}'}}
        ), 404
    try:
        result = registry.run(operation, args, _caller())
    except OperationError as exc:
        return jsonify({'ok': False, 'error': {'code': exc.code, 'message': exc.message}}), exc.status
    except Exception as exc:  # a handler failure answers with its reason, never a bare traceback
        return jsonify({'ok': False, 'error': {'code': 'operation.failed', 'message': str(exc)}}), 500
    return jsonify({'ok': True, 'result': result})
