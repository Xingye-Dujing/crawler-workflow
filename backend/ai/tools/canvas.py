"""Incremental canvas edits: one node or one wire per call.

`workflow_update` replaces a whole saved canvas. That is the right verb for "apply this draft", and
the wrong one for an external agent: a chat model asked to move one node would have to read the
entire graph, reproduce it exactly and write it back, so every edit risks the user's untouched
nodes. These verbs change exactly what they name and save through the same manager, after the
structural rules of `ai.workflow_draft` accept the result.

They write the SAVED file, never the browser's unsaved draft. A caller that edits the file the page
has open gets `reload_required` (and `canvasDirty` when the page also reports unsaved changes), so
the answer says plainly that a reload is needed instead of pretending the canvas already moved.
"""

from __future__ import annotations

import os
import re

from ai.errors import AIError
from ai.types import ToolSpec

#: A canvas is a drawing, not a database: this bounds a runaway loop that keeps adding nodes.
MAX_NODES = 400


def _manager():
    from runtime.stores import get_workflow_manager

    return get_workflow_manager()


def _refuse(tool: str, reason: str):
    raise AIError('ai.toolRefused', kind='bad_request', tool=tool, reason=reason)


def _load(args: dict, tool: str) -> tuple[str, dict]:
    """The saved canvas under this name, with the list shapes every verb below expects."""
    name = str((args or {}).get('name') or '').strip()
    if not name:
        _refuse(tool, 'name is missing')
    manager = _manager()
    clean = manager.clean_name(name)
    payload = manager.load(clean)
    if not isinstance(payload, dict) or not isinstance(payload.get('nodes'), list) or not payload['nodes']:
        raise AIError('ai.workflowNotFound', kind='not_found', name=clean)
    payload.setdefault('connections', [])
    if not isinstance(payload.get('connections'), list):
        payload['connections'] = []
    return clean, payload


def _nodes(payload: dict) -> list:
    return [node for node in payload.get('nodes') or [] if isinstance(node, dict)]


def _node(payload: dict, node_id: str) -> dict:
    for node in _nodes(payload):
        if str(node.get('id') or '') == node_id:
            return node
    _refuse('canvas', f'node {node_id!r} is not on this canvas')


def _wires(payload: dict) -> list:
    return [wire for wire in payload.get('connections') or [] if isinstance(wire, dict)]


def _save(clean: str, payload: dict, tool: str) -> None:
    """Structural legality before the write; run-time completeness is a separate question.

    A canvas is allowed to hold a node whose parameters are not filled yet — that is what drawing
    is. `workflow_draft.problems` is exactly that line: known types, params as objects, wires that
    name real nodes. The engine's run-time validation stays with `workflow_validate`.
    """
    from ai import workflow_draft

    problems = workflow_draft.problems(payload)
    if problems:
        _refuse(tool, '; '.join(problems)[:500])
    _manager().save(clean, payload)


def _answer(clean: str, payload: dict, **extra) -> dict:
    state: dict = {}
    try:
        from services import active_workflow

        state = active_workflow.read() or {}
    except Exception:  # a missing record is "no page reported", not a failed edit
        state = {}
    opened = os.path.splitext(str(state.get('file') or ''))[0]
    same = bool(opened) and opened == clean
    row = {
        'name': clean,
        'node_count': len(_nodes(payload)),
        'connection_count': len(_wires(payload)),
        'reload_required': same,
    }
    if same and state.get('dirty'):
        row['warning'] = 'canvasDirty'
        row['hint'] = '页面里这份画布还有未保存改动；先让用户保存或重新打开，再继续改文件。'
    row.update(extra)
    return row


def _next_id(nodes: list) -> str:
    used = {str(node.get('id') or '') for node in nodes}
    top = -1
    for node_id in used:
        match = re.fullmatch(r'node-(\d+)', node_id)
        if match:
            top = max(top, int(match.group(1)))
    candidate = top + 1
    while f'node-{candidate}' in used:
        candidate += 1
    return f'node-{candidate}'


def _seed_params(node_type: str) -> dict:
    from ai import vocabulary

    for row in vocabulary.workflow_schema().get('nodes') or []:
        if str(row.get('type') or '') == node_type:
            return dict(row.get('params') or {})
    return {}


def tool_canvas_add_node(args: dict, _ctx: dict) -> dict:
    from engine.workflow import NODE_TYPES

    clean, payload = _load(args, 'canvas_add_node')
    nodes = _nodes(payload)
    if len(nodes) >= MAX_NODES:
        _refuse('canvas_add_node', f'this canvas already has {len(nodes)} nodes')
    node_type = str((args or {}).get('type') or '').strip()
    if node_type not in NODE_TYPES:
        _refuse('canvas_add_node', f'type {node_type!r} is not a node type; call workflow_schema for the list')
    params = _seed_params(node_type)
    given = args.get('params')
    if isinstance(given, dict):
        params.update(given)
    x = args.get('x')
    y = args.get('y')
    if not isinstance(x, (int, float)):
        x = max([int(node.get('x') or 0) for node in nodes] or [0]) + 260
    if not isinstance(y, (int, float)):
        y = 40
    node = {
        'id': _next_id(nodes),
        'type': node_type,
        'title': str(args.get('title') or node_type),
        'params': params,
        'x': int(x),
        'y': int(y),
        'folded': False,
    }
    payload['nodes'] = nodes + [node]
    _save(clean, payload, 'canvas_add_node')
    return _answer(clean, payload, node=node)


def tool_canvas_update_node(args: dict, _ctx: dict) -> dict:
    clean, payload = _load(args, 'canvas_update_node')
    node_id = str((args or {}).get('node_id') or '').strip()
    if not node_id:
        _refuse('canvas_update_node', 'node_id is missing')
    node = _node(payload, node_id)
    if 'type' in (args or {}) and str(args.get('type') or '') != str(node.get('type') or ''):
        _refuse('canvas_update_node', 'the node type cannot be changed; add a new node and rewire instead')
    if 'title' in (args or {}):
        node['title'] = str(args.get('title') or '')
    params = args.get('params')
    if isinstance(params, dict):
        current = node.get('params') if isinstance(node.get('params'), dict) else {}
        current.update(params)
        node['params'] = current
    for axis in ('x', 'y'):
        value = args.get(axis)
        if isinstance(value, (int, float)):
            node[axis] = int(value)
    _save(clean, payload, 'canvas_update_node')
    return _answer(clean, payload, node=node)


def tool_canvas_remove_node(args: dict, _ctx: dict) -> dict:
    clean, payload = _load(args, 'canvas_remove_node')
    node_id = str((args or {}).get('node_id') or '').strip()
    if not node_id:
        _refuse('canvas_remove_node', 'node_id is missing')
    _node(payload, node_id)
    nodes = _nodes(payload)
    if len(nodes) <= 1:
        _refuse('canvas_remove_node', 'a canvas needs at least one node')
    payload['nodes'] = [node for node in nodes if str(node.get('id') or '') != node_id]
    kept, dropped = [], 0
    for wire in _wires(payload):
        if node_id in (str(wire.get('from') or ''), str(wire.get('to') or '')):
            dropped += 1
        else:
            kept.append(wire)
    payload['connections'] = kept
    _save(clean, payload, 'canvas_remove_node')
    return _answer(clean, payload, removed_node=node_id, removed_connections=dropped)


def tool_canvas_connect(args: dict, _ctx: dict) -> dict:
    clean, payload = _load(args, 'canvas_connect')
    source = str((args or {}).get('source') or '').strip()
    target = str((args or {}).get('target') or '').strip()
    if not source or not target:
        _refuse('canvas_connect', 'source and target are both required')
    if source == target:
        _refuse('canvas_connect', 'a node cannot be wired to itself')
    ids = {str(node.get('id') or '') for node in _nodes(payload)}
    for end in (source, target):
        if end not in ids:
            _refuse('canvas_connect', f'node {end!r} is not on this canvas')
    for wire in _wires(payload):
        if str(wire.get('from') or '') == source and str(wire.get('to') or '') == target:
            return _answer(clean, payload, connection={'from': source, 'to': target}, created=False)
    payload['connections'] = _wires(payload) + [{'from': source, 'to': target}]
    _save(clean, payload, 'canvas_connect')
    return _answer(clean, payload, connection={'from': source, 'to': target}, created=True)


def tool_canvas_disconnect(args: dict, _ctx: dict) -> dict:
    clean, payload = _load(args, 'canvas_disconnect')
    source = str((args or {}).get('source') or '').strip()
    target = str((args or {}).get('target') or '').strip()
    if not source or not target:
        _refuse('canvas_disconnect', 'source and target are both required')
    kept = [
        wire
        for wire in _wires(payload)
        if not (str(wire.get('from') or '') == source and str(wire.get('to') or '') == target)
    ]
    removed = len(_wires(payload)) - len(kept)
    payload['connections'] = kept
    if removed:
        _save(clean, payload, 'canvas_disconnect')
    return _answer(clean, payload, removed_connections=removed)


TOOLS = (
    ToolSpec(
        'canvas_add_node',
        'Add ONE node to a SAVED workflow and return its new id (for example node-3). Params are '
        'seeded from the node type and merged with the ones you pass. Call workflow_schema first if '
        'the type is unknown. Writes the file, not the browser draft; reload_required says whether '
        'the open canvas must be reopened.',
        {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'type': {'type': 'string'},
                'title': {'type': 'string'},
                'params': {'type': 'object'},
                'x': {'type': 'integer'},
                'y': {'type': 'integer'},
            },
            'required': ['name', 'type'],
        },
        handler=tool_canvas_add_node,
        permission='write:project',
    ),
    ToolSpec(
        'canvas_update_node',
        'Change ONE node of a saved workflow: title, params (merged, not replaced) or position. The '
        'node type cannot be changed. Use canvas_add_node plus canvas_connect instead.',
        {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'node_id': {'type': 'string'},
                'title': {'type': 'string'},
                'params': {'type': 'object'},
                'x': {'type': 'integer'},
                'y': {'type': 'integer'},
            },
            'required': ['name', 'node_id'],
        },
        handler=tool_canvas_update_node,
        permission='write:project',
    ),
    ToolSpec(
        'canvas_remove_node',
        'Remove ONE node and every wire that touches it from a saved workflow. Refused when it is the last node.',
        {
            'type': 'object',
            'properties': {'name': {'type': 'string'}, 'node_id': {'type': 'string'}},
            'required': ['name', 'node_id'],
        },
        handler=tool_canvas_remove_node,
        permission='write:project',
    ),
    ToolSpec(
        'canvas_connect',
        'Wire a source node to a target node in a saved workflow. Idempotent: an existing wire is '
        'reported with created=false instead of failing.',
        {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'source': {'type': 'string'},
                'target': {'type': 'string'},
            },
            'required': ['name', 'source', 'target'],
        },
        handler=tool_canvas_connect,
        permission='write:project',
    ),
    ToolSpec(
        'canvas_disconnect',
        'Remove the wire(s) from a source node to a target node in a saved workflow; removing a wire '
        'that is not there answers removed_connections=0 rather than failing.',
        {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'source': {'type': 'string'},
                'target': {'type': 'string'},
            },
            'required': ['name', 'source', 'target'],
        },
        handler=tool_canvas_disconnect,
        permission='write:project',
    ),
)
