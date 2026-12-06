"""采析绘 over the Model Context Protocol — every tool the assistant can call, one registry.

An MCP client (an editor, ChatGPT's connector layer, another agent) must see exactly what this
product offers the in-app assistant. The list is not written here: it is ``ai.tools.TOOLS``, the
product's own declaration table, so a new tool reaches MCP in the same commit that registers it.
Names are the assistant's names (``workflow_current``, ``dataset_query``, ``canvas_add_node``, …),
schemas are the same JSON Schemas, and execution is the host's own handler — never a copy.

The surface deliberately depends on the DOMAIN registry, not on any agent runtime: the assistant's
engine is replaceable, the verbs are not. A framework that disappears must not take the MCP server
with it.

The module is transport-free: :func:`handle` answers one JSON-RPC request, :func:`serve` reads
line-delimited JSON from a stream pair (``tools/mcp_server.py``), and ``api/mcp.py`` exposes the
same handler at ``POST /api/mcp`` for an HTTP client.
"""

from __future__ import annotations

import json

from capabilities_kernel.operations import OperationError

PROTOCOL_VERSION = '2026-07-28'
SERVER_INFO = {'name': 'caixihui', 'version': '2.1.0'}


def _operations():
    """The product's operations — the one declaration every surface reads.

    Registered lazily: this module is also started from a bare stdio server where the rest of the
    app has not been imported yet, and a tool handler may pull pandas/Selenium at call time.
    """
    from capabilities_kernel import operations
    from surfaces import register_all

    register_all()
    return operations


def tools(turn: str = '', profile: str = '') -> list[dict]:
    """Every public operation this caller may use, as MCP declares it.

    A caller with no turn scope (the CLI, a host bundle, an editor) gets the whole surface, as it
    always has. A turn is scoped: ``read`` shows only read-only operations, ``project`` adds the
    writes that change this project, ``full`` adds spending and destroying ones. ``turn`` also adds
    ``present_artifact``, the one tool a turn needs and a host never sees.
    """
    scope = _scope(turn, profile)
    rows = [
        operation.tool()
        for operation in _operations().all_operations()
        if 'mcp' in operation.surface and _visible(operation, scope)
    ]
    if turn:
        rows = [*rows, dict(_ARTIFACT_TOOL)]
    return rows


def _scope(turn: str = '', profile: str = '') -> str:
    """The owner's choice for this turn, else the stdio read-only switch (``''`` = unrestricted)."""
    from ai.agents import consent

    armed = consent.scope(turn) if turn else ''
    if armed:
        return armed
    return 'read' if str(profile or '') == 'read' else ''


def _visible(operation, scope: str) -> bool:
    """Whether one operation belongs to this scope; ``''`` is the unrestricted host surface."""
    if not scope or scope == 'full':
        return True
    if bool((operation.annotations or {}).get('readOnlyHint')):
        return True
    if scope != 'project':
        return False
    # Spending an account, destroying recorded work, or running a program needs the full scope: a
    # project edit is reversible, a crawl and a delete are not.
    if bool(operation.approval):
        return False
    permissions = tuple(str(item) for item in (operation.permissions or ()))
    if any(item.startswith('exec:') for item in permissions):
        return False
    return 'write:project' in permissions


def _consented(operation, scope: str) -> bool:
    """A full-scope turn's owner already consented to the spend/destroy this call is."""
    return scope == 'full' and bool(operation.approval)


#: The artifact proposal an external agent may make: the same card the built-in assistant produces.
#: It is a proposal, never an applied change, so it is offered in every scope.
_ARTIFACT_TOOL = {
    'name': 'present_artifact',
    'description': (
        'Propose an artifact the owner applies with one click (workflow, chart_spec, report, skill_draft…). '
        'The payload is the exact thing to apply, not a description of it. Use it when the owner should decide.'
    ),
    'inputSchema': {
        'type': 'object',
        'properties': {
            'kind': {'type': 'string', 'description': 'The artifact kind, e.g. workflow or chart_spec.'},
            'payload': {'type': 'object', 'description': 'The exact payload to apply.'},
            'summary': {'type': 'string', 'description': 'One line the card shows.'},
        },
        'required': ['kind', 'payload'],
    },
    'annotations': {
        'readOnlyHint': False,
        'destructiveHint': False,
        'idempotentHint': False,
        'openWorldHint': False,
    },
}


def call_tool(name: str, arguments: dict | None, turn: str = '', profile: str = '') -> dict:
    """Run one operation through the product's own registry; a refusal is data, not a transport error."""
    if str(name) == 'present_artifact':
        if not turn:
            return _tool_error('present_artifact is only available inside a turn')
        args = arguments if isinstance(arguments, dict) else {}
        from ai.agents import artifacts

        artifacts.offer(
            str(turn), str(args.get('kind') or ''), args.get('payload') or {}, str(args.get('summary') or '')
        )
        return _tool_result({'ok': True, 'queued': True})
    operation = _operations().by_tool_name(name)
    if operation is None:
        raise KeyError(f'unknown tool {name!r}; call tools/list for the current surface')
    scope = _scope(turn, profile)
    if not _visible(operation, scope):
        from i18n import t

        return _tool_error(t('ai.mcpScope', tool=str(name), scope=scope))
    args = arguments if isinstance(arguments, dict) else {}
    try:
        content = _operations().run(
            operation,
            args,
            {
                'caller': 'mcp',
                'account': 'default',
                'conversation_id': '',
                'turn_id': str(turn or ''),
                'provider_id': '',
                'cancel_event': None,
                # A full-scope turn's owner already answered the one question an approval asks.
                'approved': _consented(operation, scope),
            },
        )
    except OperationError as exc:
        return _tool_error(f'{exc.code}: {exc.message}')
    except Exception as exc:  # the caller reads the product's sentence, never a dropped line
        message = str(getattr(exc, 'message', '') or exc) or exc.__class__.__name__
        return _tool_error(message)
    return _tool_result(content, structured=bool(operation.output_schema))


def _tool_result(payload, *, structured: bool = False) -> dict:
    text = json.dumps(payload, ensure_ascii=False, default=str)
    result = {'content': [{'type': 'text', 'text': text}]}
    # MCP clients that enforce an outputSchema (OpenCode does) require the same value as structured
    # content; a text-only answer to a tool that declared a schema is refused before the model reads it.
    if structured and isinstance(payload, dict):
        result['structuredContent'] = payload
    return result


def _tool_error(message: str) -> dict:
    return {'content': [{'type': 'text', 'text': message}], 'isError': True}


def _error(identifier, code: int, message: str) -> dict:
    return {'jsonrpc': '2.0', 'id': identifier, 'error': {'code': code, 'message': message}}


def handle(request, turn: str = '', profile: str = '') -> dict | None:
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
                '采析绘 workflow engine. Start with capability_list for the legal vocabulary, '
                'workflow_current/workflow_node for the open canvas, then dataset_*/run_*/workflow_* '
                'to inspect and change real work. Read tools are marked readOnlyHint; a write executes '
                'for real. For a single canvas edit prefer canvas_add_node / canvas_update_node / '
                'canvas_connect / canvas_disconnect over rewriting the whole file.'
            ),
        }
    elif method == 'ping':
        result = {}
    elif method == 'tools/list':
        result = {'tools': tools(turn, profile)}
    elif method == 'tools/call':
        try:
            result = call_tool(str(params.get('name') or ''), params.get('arguments'), turn, profile)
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
    import os

    from core import refs

    profile = 'read' if refs.as_bool(os.environ.get('CIXI_MCP_READONLY')) else ''
    for line in instream:
        text = str(line).strip()
        if not text:
            continue
        try:
            request = json.loads(text)
        except json.JSONDecodeError as exc:
            response = _error(None, -32700, f'parse error: {exc.msg}')
        else:
            response = handle(request, profile=profile)
        if response is None:
            continue
        outstream.write(json.dumps(response, ensure_ascii=False, default=str) + '\n')
        outstream.flush()
