"""A minimal MCP client: enough to list one server's tools and call one of them.

A ``mcp-server`` pack is a remote MCP endpoint whose tools the assistant may call. This module
speaks the two methods that need (``initialize`` + ``tools/list`` / ``tools/call``) over the
Streamable HTTP transport, keeping the session id the server hands out for the one conversation it
belongs to.

It is deliberately small: no resources, no prompts, no sampling, no pagination. A tool list that
needs a cursor is asked once more by the installer, and the result stored; the model never drives
protocol details.

Each call performs its own handshake. A remote server is allowed to tie a session to a connection,
and a stateless call that reuses a dead session would fail with a protocol error the user cannot
act on; two round trips per call is the honest price.
"""

from __future__ import annotations

import contextlib
import json

from ai.errors import AIError

PROTOCOL_VERSION = '2025-06-18'
SESSION_HEADER = 'Mcp-Session-Id'
MAX_BODY = 4000


def _parse(response) -> dict:
    """One JSON-RPC answer from a JSON body or a single SSE frame."""
    content_type = str(response.headers.get('Content-Type') or '')
    text = response.text or ''
    if 'event-stream' in content_type:
        for line in text.splitlines():
            if line.startswith('data: '):
                text = line[len('data: ') :]
                break
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise AIError('ai.mcpBadResponse', kind='bad_response', detail=text[:200]) from exc
    if not isinstance(payload, dict):
        raise AIError('ai.mcpBadResponse', kind='bad_response', detail=text[:200])
    error = payload.get('error')
    if isinstance(error, dict):
        raise AIError('ai.mcpError', kind='error', detail=str(error.get('message') or error.get('code') or '')[:200])
    return payload.get('result') if isinstance(payload.get('result'), dict) else {}


def _post(url: str, payload: dict, session: str = '', timeout: int = 20):
    import requests

    headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
    if session:
        headers[SESSION_HEADER] = session
    try:
        response = requests.post(url, json=payload, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        raise AIError('ai.mcpUnreachable', kind='network', detail=str(exc)[:200]) from exc
    if response.status_code >= 400:
        raise AIError('ai.mcpUnreachable', kind='network', detail=f'{response.status_code} {response.text[:160]}')
    return response


def _handshake(url: str, timeout: int) -> str:
    """``initialize`` (then ``initialized``) and the session id the server returns, if any."""
    response = _post(
        url,
        {
            'jsonrpc': '2.0',
            'id': 1,
            'method': 'initialize',
            'params': {
                'protocolVersion': PROTOCOL_VERSION,
                'capabilities': {},
                'clientInfo': {'name': 'cixi', 'version': '1.0.0'},
            },
        },
        timeout=timeout,
    )
    session = str(response.headers.get(SESSION_HEADER) or '')
    _parse(response)
    # A notification some servers do not implement; the tool methods still answer.
    with contextlib.suppress(AIError):
        _post(url, {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, session, timeout)
    return session


def list_tools(url: str, timeout: int = 20) -> list[dict]:
    """Every tool the server declares, as ``{name, description, inputSchema}`` (pagination once)."""
    session = _handshake(url, timeout)
    rows: list[dict] = []
    cursor = ''
    for _page in range(5):
        params = {'cursor': cursor} if cursor else {}
        result = _parse(
            _post(url, {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': params}, session, timeout)
        )
        for tool in result.get('tools') or ():
            if not isinstance(tool, dict) or not str(tool.get('name') or '').strip():
                continue
            rows.append(
                {
                    'name': str(tool['name']),
                    'description': str(tool.get('description') or ''),
                    'inputSchema': tool.get('inputSchema') or {'type': 'object', 'properties': {}},
                }
            )
        cursor = str(result.get('nextCursor') or '')
        if not cursor:
            break
    return rows


def call_tool(url: str, name: str, arguments: dict, timeout: int = 60) -> dict:
    """Call one tool; the answer is the server's own text, parsed once when it is JSON."""
    session = _handshake(url, timeout)
    result = _parse(
        _post(
            url,
            {
                'jsonrpc': '2.0',
                'id': 2,
                'method': 'tools/call',
                'params': {'name': str(name), 'arguments': arguments if isinstance(arguments, dict) else {}},
            },
            session,
            timeout,
        )
    )
    text = ''
    for item in result.get('content') or ():
        if isinstance(item, dict) and str(item.get('type') or '') == 'text':
            text += str(item.get('text') or '')
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    return {
        'ok': not bool(result.get('isError')),
        'data': data if data is not None else text[:MAX_BODY],
        'truncated': len(text) > MAX_BODY,
    }
