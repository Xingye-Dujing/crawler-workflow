"""采析绘 over the Model Context Protocol — every tool the assistant can call, one registry.

An MCP client (an editor, ChatGPT's connector layer, another agent) must see exactly what this
product offers the in-app assistant. The list is not written here: it is ``AgentWorkspace.tools``,
the same registry the turn loop dispatches through, so a new tool reaches MCP in the same commit
that registers it. Names are the assistant's names (``workflow_current``, ``dataset_query``, …),
schemas are the same JSON Schemas, and execution is the host's own gated handler — never a copy.

The module is transport-free: :func:`handle` answers one JSON-RPC request, :func:`serve` reads
line-delimited JSON from a stream pair (``tools/mcp_server.py``), and ``api/mcp.py`` exposes the
same handler at ``POST /api/mcp`` for an HTTP client.
"""

from __future__ import annotations

import json

PROTOCOL_VERSION = '2025-06-18'
SERVER_INFO = {'name': 'caixihui', 'version': '2.0.0'}

#: Control tools pause a turn for a human answer; an MCP caller has no turn to pause. They are not
#: tools in this surface (the assistant still has them).
CONTROL_TOOLS = frozenset(
    {'ask_user_question', 'update_plan', 'present_artifact', 'request_approval', 'recipe_start', 'recipe_skip'}
)

_BRIDGE = None


def _workspace():
    """The default account's workspace, built once per process.

    The same object the web app uses: its ``tools`` registry was filled by the host adapter at
    construction, so this surface cannot drift from the assistant's tool list.
    """
    global _BRIDGE
    if _BRIDGE is None:
        from ai_host.manager import WorkspaceManager

        _BRIDGE = WorkspaceManager()
    return _BRIDGE.workspace('default')


def tools() -> list[dict]:
    """Every executable tool, as MCP declares it."""
    workspace = _workspace()
    rows = []
    for name in sorted(workspace.tools.names()):
        if name in CONTROL_TOOLS:
            continue
        spec = workspace.tools.get(name)
        if spec is None or bool(getattr(spec, 'control', False)):
            continue
        rows.append(
            {
                'name': name,
                'description': str(getattr(spec, 'description', '') or ''),
                'inputSchema': getattr(spec, 'parameters', None) or {'type': 'object', 'properties': {}},
            }
        )
    return rows


def call_tool(name: str, arguments: dict | None) -> dict:
    """Run one tool through the product's own registry; a refusal is data, not a transport error."""
    workspace = _workspace()
    spec = workspace.tools.get(name)
    if spec is None or bool(getattr(spec, 'control', False)):
        raise KeyError(f'unknown tool {name!r}; call tools/list for the current surface')
    args = arguments if isinstance(arguments, dict) else {}
    try:
        content = workspace.tools.execute(
            name,
            args,
            {
                'account': 'default',
                'conversation_id': '',
                'turn_id': '',
                'provider_id': '',
                'cancel_event': None,
            },
        )
    except Exception as exc:  # the caller reads the product's sentence, never a dropped line
        message = str(getattr(exc, 'message', '') or exc) or exc.__class__.__name__
        return _tool_error(message)
    return _tool_result(content)


def _tool_result(payload) -> dict:
    return {'content': [{'type': 'text', 'text': json.dumps(payload, ensure_ascii=False, default=str)}]}


def _tool_error(message: str) -> dict:
    return {'content': [{'type': 'text', 'text': message}], 'isError': True}


def _error(identifier, code: int, message: str) -> dict:
    return {'jsonrpc': '2.0', 'id': identifier, 'error': {'code': code, 'message': message}}


def handle(request) -> dict | None:
    """Answer one JSON-RPC request; a notification (no ``id``) answers ``None``."""
    if not isinstance(request, dict):
        return _error(None, -32600, 'a JSON-RPC request is an object')
    identifier = request.get('id')
    method = str(request.get('method') or '')
    params = request.get('params') if isinstance(request.get('params'), dict) else {}
    if identifier is None:
        return None
    if method == 'initialize':
        result = {
            'protocolVersion': str(params.get('protocolVersion') or PROTOCOL_VERSION),
            'capabilities': {'tools': {'listChanged': False}},
            'serverInfo': dict(SERVER_INFO),
            'instructions': (
                '采析绘 workflow engine. Start with workflow_current to see the open canvas, '
                'workflow_node for one node, workflow_schema for the legal vocabulary, then '
                'dataset_*/run_*/workflow_* to inspect and change real work. Writes are real.'
            ),
        }
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = {'tools': tools()}
    elif method == 'tools/call':
        try:
            result = call_tool(str(params.get('name') or ''), params.get('arguments'))
        except KeyError as exc:
            message = exc.args[0] if exc.args else 'unknown tool'
            return _error(identifier, -32602, str(message))
        except Exception as exc:
            return _error(identifier, -32603, f'{type(exc).__name__}: {exc}')
    else:
        return _error(identifier, -32601, f'unknown method {method!r}')
    return {'jsonrpc': '2.0', 'id': identifier, 'result': result}


def serve(instream, outstream) -> None:
    """Line-delimited JSON over a stream pair (stdio); one malformed line is answered."""
    for line in instream:
        text = str(line).strip()
        if not text:
            continue
        try:
            request = json.loads(text)
        except json.JSONDecodeError as exc:
            response = _error(None, -32700, f'parse error: {exc.msg}')
        else:
            response = handle(request)
        if response is None:
            continue
        outstream.write(json.dumps(response, ensure_ascii=False, default=str) + '\n')
        outstream.flush()
