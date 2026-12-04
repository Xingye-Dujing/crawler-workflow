"""Saved-workflow management, and the export shelf beside it.

Every mutating verb validates BEFORE the write (an unloadable canvas never replaces a working one),
audits one durable line per act, and refuses by name (`workflowNotFound`, `workflowNameTaken`,
`workflowDraftInvalid`).
"""

import logging
import os

from runtime import account_context

from ai.errors import AIError
from ai.types import ToolSpec

logger = logging.getLogger('ai.tools')


def tool_workflow_schema(_args: dict, _ctx: dict) -> dict:
    """The whole legal vocabulary: node types with seed params, the file shape and the rules."""
    from ai import vocabulary

    return vocabulary.workflow_schema()


def tool_workflow_validate(args: dict, _ctx: dict) -> dict:
    from ai import workflow_draft

    payload = args.get('workflow') if isinstance(args.get('workflow'), dict) else args.get('payload')
    if not isinstance(payload, dict):
        raise AIError('ai.toolRefused', kind='bad_request', tool='workflow_validate', reason='workflow is missing')
    return workflow_draft.validate(payload)


def _workflow_manager():
    from runtime.stores import get_workflow_manager

    return get_workflow_manager()


def _audit(action: str, name: str, ctx: dict | None = None) -> None:
    """One durable line per management act.

    The transcript and ``agent_steps`` already carry the call; this log line is what an operator
    reads after the fact, and it names the account because the same checkout can serve several.
    """
    from i18n import t

    logger.info(
        t(
            'ai.auditLog',
            action=action,
            name=name,
            account=account_context.scope_key(),
            conversation=str((ctx or {}).get('conversation_id') or ''),
        )
    )


def _workflow_name(args: dict, tool: str) -> str:
    name = str((args or {}).get('name') or '').strip()
    if not name:
        raise AIError('ai.toolRefused', kind='bad_request', tool=tool, reason='name is missing')
    return name


def tool_workflow_list(_args: dict, _ctx: dict) -> dict:
    rows = _workflow_manager().describe()
    return {'workflows': rows, 'count': len(rows)}


def _node_list(payload: dict) -> list:
    """Node rows whatever shape the caller stored them in (the canvas keys drafts by id)."""
    raw = (payload or {}).get('nodes') or []
    if isinstance(raw, dict):
        return [dict(value, id=value.get('id') or key) for key, value in raw.items() if isinstance(value, dict)]
    return [node for node in raw if isinstance(node, dict)]


def _wire_list(payload: dict) -> list:
    for key in ('connections', 'edges'):
        rows = (payload or {}).get(key)
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]
    return []


def _active_payload(name: str = '') -> tuple[str, dict, dict]:
    """The payload to read nodes from: the browser's open draft first, the saved file second.

    A question about a node must see what the user sees. The page reports its draft to
    ``services.active_workflow``; a saved file is the fallback for an MCP client or a page that has
    not reported yet. Returns ``(file, payload, state)``.
    """
    from services import active_workflow

    state = active_workflow.read()
    file_name = str(name or state.get('file') or '')
    draft = state.get('draft') if isinstance(state.get('draft'), dict) else None
    if draft and (not name or file_name == str(state.get('file') or '')):
        return file_name, draft, state
    if file_name:
        payload = _workflow_manager().load(file_name)
        if payload is not None:
            return file_name, payload, state
    if draft:
        return file_name, draft, state
    return file_name, {}, state


def tool_workflow_current(args: dict, _ctx: dict) -> dict:
    """What the user has open right now: the file, the run name and every node on the canvas."""
    name = str((args or {}).get('name') or '')
    file_name, payload, state = _active_payload(name)
    if not payload:
        return {
            'open': False,
            'file': '',
            'hint': '没有已打开或已保存的工作流。用 workflow_list 选择，或让用户先打开一个文件。',
        }
    nodes = _node_list(payload)
    selected = str((args or {}).get('node_id') or state.get('selected_node') or '')
    manager = _workflow_manager()
    saved = bool(file_name) and manager.exists(file_name)
    return {
        'open': True,
        'file': file_name,
        'name': str(state.get('name') or ''),
        'dirty': bool(state.get('dirty')),
        'saved': saved,
        'path': os.path.basename(manager.path_for(file_name)) if saved else '',
        'selected_node': selected,
        'nodes': [
            {
                'id': str(node.get('id') or ''),
                'type': str(node.get('type') or ''),
                'title': str(node.get('title') or ''),
                'selected': bool(selected) and str(node.get('id') or '') == selected,
            }
            for node in nodes
        ],
        'connections': _wire_list(payload),
        'settings': payload.get('settings') or {},
    }


def tool_workflow_node(args: dict, _ctx: dict) -> dict:
    """One node in full: its params, its wires, its type's declared parameters and last-run output.

    This is the question a canvas reader actually asks ("这个节点配置了什么、连到哪、上次跑出几行"),
    and a workflow LIST cannot answer it. The draft wins over the saved file: an unsaved edit is
    what is on screen.
    """
    node_id = str((args or {}).get('node_id') or (args or {}).get('id') or '').strip()
    if not node_id:
        raise AIError('ai.toolRefused', kind='bad_request', tool='workflow_node', reason='node_id is missing')
    file_name, payload, state = _active_payload(str((args or {}).get('name') or ''))
    nodes = _node_list(payload)
    node = next((row for row in nodes if str(row.get('id') or '') == node_id), None)
    if node is None:
        raise AIError('ai.workflowNodeNotFound', kind='not_found', node=node_id, name=file_name or '')
    wires = _wire_list(payload)
    upstream = [
        {'id': str(wire.get('from') or ''), 'title': _node_title(nodes, str(wire.get('from') or ''))}
        for wire in wires
        if str(wire.get('to') or '') == node_id
    ]
    downstream = [
        {'id': str(wire.get('to') or ''), 'title': _node_title(nodes, str(wire.get('to') or ''))}
        for wire in wires
        if str(wire.get('from') or '') == node_id
    ]
    node_type = str(node.get('type') or '')
    declared = next((row for row in _node_catalog() if row.get('type') == node_type), None)
    result = {
        'file': file_name,
        'dirty': bool(state.get('dirty')),
        'node': node,
        'type': declared or {'type': node_type},
        'upstream': upstream,
        'downstream': downstream,
    }
    run_id = str((args or {}).get('run_id') or '')
    if not run_id:
        run_id = _latest_run_id(str(state.get('name') or file_name))
    if run_id:
        result.update(_node_run_detail(run_id, node_id))
    return result


def _node_title(nodes: list, node_id: str) -> str:
    for row in nodes:
        if str(row.get('id') or '') == node_id:
            return str(row.get('title') or row.get('type') or '')
    return ''


def _node_catalog() -> list:
    from ai.vocabulary import node_catalog

    return node_catalog()


def _latest_run_id(workflow_name: str) -> str:
    if not workflow_name:
        return ''
    try:
        from runtime.stores import get_run_store

        for row in get_run_store().run_ledger():
            if str(row.get('workflow_name') or '') == workflow_name:
                return str(row.get('run_id') or row.get('id') or '')
    except Exception:
        return ''
    return ''


def _node_run_detail(run_id: str, node_id: str) -> dict:
    """The node's last stored status and a small sample of what it produced."""
    try:
        from runtime.stores import get_run_store

        store = get_run_store()
        status = (store.node_statuses(run_id) or {}).get(node_id) or {}
        total, rows = store.load_rows_page(run_id, node_id, 0, 5)
    except Exception as exc:
        return {'run': {'run_id': run_id, 'error': str(exc)[:200]}}
    return {
        'run': {
            'run_id': run_id,
            'status': status.get('status') or '',
            'rows': int(status.get('row_count') or total or 0),
            'error': str(status.get('error') or '')[:400],
            'sample': rows,
            'sample_truncated': total > len(rows),
        }
    }


def tool_workflow_read(args: dict, _ctx: dict) -> dict:
    """One saved file in full: the model needs the exact nodes/connections to edit it."""
    name = _workflow_name(args, 'workflow_read')
    manager = _workflow_manager()
    payload = manager.load(name)
    if payload is None:
        raise AIError('ai.workflowNotFound', kind='not_found', name=name)
    nodes = payload.get('nodes') or []
    return {
        'name': manager.clean_name(name),
        'nodes': len(nodes),
        'connections': len(payload.get('connections') or []),
        'workflow': payload,
    }


def tool_workflow_update(args: dict, ctx: dict) -> dict:
    """Overwrite one saved workflow after the engine accepts it.

    Validation runs BEFORE the write, so an unloadable canvas never replaces a working one.
    """
    from ai import workflow_draft

    name = _workflow_name(args, 'workflow_update')
    payload = args.get('workflow') if isinstance(args.get('workflow'), dict) else None
    if payload is None:
        raise AIError('ai.toolRefused', kind='bad_request', tool='workflow_update', reason='workflow is missing')
    validation = workflow_draft.validate(payload)
    if not validation.get('ok'):
        problems = list(validation.get('structural') or []) + list(validation.get('engine') or [])
        raise AIError('ai.workflowDraftInvalid', kind='bad_request', detail='; '.join(problems)[:800])
    manager = _workflow_manager()
    if not manager.exists(name):
        raise AIError('ai.workflowNotFound', kind='not_found', name=name)
    try:
        path = manager.save(manager.clean_name(name), payload)
    except OSError as exc:
        raise AIError('ai.workflowSaveFailed', kind='error', detail=str(exc)[:200]) from exc
    _audit('workflow_update', name, ctx)
    return {
        'ok': True,
        'name': manager.clean_name(name),
        'path': os.path.basename(path),
        'nodes': len(payload.get('nodes') or []),
    }


def tool_workflow_rename(args: dict, ctx: dict) -> dict:
    old = _workflow_name(args, 'workflow_rename')
    new = str(args.get('new_name') or '').strip()
    if not new:
        raise AIError('ai.toolRefused', kind='bad_request', tool='workflow_rename', reason='new_name is missing')
    manager = _workflow_manager()
    if not manager.exists(old):
        raise AIError('ai.workflowNotFound', kind='not_found', name=old)
    try:
        renamed = manager.rename(old, new)
    except FileExistsError as exc:
        raise AIError('ai.workflowNameTaken', kind='bad_request', name=manager.clean_name(new)) from exc
    if renamed is None:
        raise AIError('ai.workflowNotFound', kind='not_found', name=old)
    _audit('workflow_rename', f'{old} -> {renamed}', ctx)
    return {'ok': True, 'previous': old, 'name': renamed}


def tool_workflow_delete(args: dict, ctx: dict) -> dict:
    """Delete one saved workflow; the act is audited."""
    name = _workflow_name(args, 'workflow_delete')
    manager = _workflow_manager()
    if not manager.exists(name):
        raise AIError('ai.workflowNotFound', kind='not_found', name=name)
    manager.delete(name)
    _audit('workflow_delete', name, ctx)
    return {'ok': True, 'deleted': manager.clean_name(name)}


def tool_workflow_export(args: dict, ctx: dict) -> dict:
    """Write a project bundle (workflow + its datasets/templates) into this account's exports."""
    from runtime import paths

    from services.exports.writer import save_bytes
    from services.workflows.bundle import build_bundle

    name = _workflow_name(args, 'workflow_export')
    manager = _workflow_manager()
    if not manager.exists(name):
        raise AIError('ai.workflowNotFound', kind='not_found', name=name)
    try:
        payload, filename, warnings = build_bundle([name], workflow_manager=manager)
        saved = save_bytes(paths.active().export_dir, filename, payload)
    except AIError:
        raise
    except Exception as exc:
        raise AIError('ai.exportSaveFailed', kind='error', detail=str(exc)[:300]) from exc
    _audit('workflow_export', f'{name} -> {saved["name"]}', ctx)
    return {
        'ok': True,
        'workflow': manager.clean_name(name),
        'export': saved['name'],
        'bytes': saved['size'],
        'warnings': warnings,
    }


def tool_workflow_run(args: dict, ctx: dict) -> dict:
    """Start a SAVED workflow through the schedule's own start path (one begin_run, one slot)."""
    from engine.run_schedule import start_scheduled_run
    from i18n import get_lang

    name = _workflow_name(args, 'workflow_run')
    manager = _workflow_manager()
    if not manager.exists(name):
        raise AIError('ai.workflowNotFound', kind='not_found', name=name)
    answer = start_scheduled_run({'workflow': name, 'name': name, 'lang': get_lang()}, manual=True)
    if not answer.get('ok'):
        raise AIError('ai.workflowRunFailed', kind='error', name=name, detail=str(answer.get('error') or '')[:300])
    _audit('workflow_run', name, ctx)
    return {
        'ok': True,
        'workflow': manager.clean_name(name),
        'run_id': answer.get('run_id') or '',
        'queued': bool(answer.get('queued')),
    }


def tool_workflow_stop(_args: dict, ctx: dict) -> dict:
    """Stop the account's live run through the same function the 停止 button uses."""
    from engine import run as run_engine

    answer = run_engine.stop_run()
    body = answer.get('body') or {}
    if not body.get('ok'):
        raise AIError('ai.workflowStopFailed', kind='bad_request', detail=str(body.get('error') or '')[:300])
    _audit('workflow_stop', 'current run', ctx)
    return body


def tool_export_list(_args: dict, _ctx: dict) -> dict:
    """The export shelf as the grouped tree: one row per run/manual folder, files inside."""
    from runtime import paths, stores

    from services.exports.groups import build_tree

    groups = build_tree(
        paths.active().export_dir,
        stores.get_run_store().run_ledger(),
        limit=100,
    )
    return {
        'groups': [
            {
                'id': group['id'],
                'label': group['label'],
                'kind': group['kind'],
                'run_id': group.get('run_id') or '',
                'files': [row['name'] for row in group['files']],
            }
            for group in groups
        ],
        'count': sum(len(group['files']) for group in groups),
    }


def tool_export_delete(args: dict, ctx: dict) -> dict:
    """Delete one exported file; the act is audited."""
    from runtime import paths, stores

    from services.exports.browser import delete_export_file
    from services.exports.groups import resolve_listed_member

    name = str(args.get('name') or '').strip()
    if not name:
        raise AIError('ai.toolRefused', kind='bad_request', tool='export_delete', reason='name is missing')
    store = stores.get_run_store()
    row = store.find_file(name)
    group = str(args.get('group') or '').strip() or str((row or {}).get('group') or '')
    path, resolved_group = resolve_listed_member(paths.active().export_dir, group, name)
    if not path or not delete_export_file(os.path.dirname(path), os.path.basename(path)):
        raise AIError('ai.exportNotFound', kind='not_found', name=name)
    store.forget_file(name, group=resolved_group or group)
    _audit('export_delete', name, ctx)
    return {'ok': True, 'deleted': name, 'group': resolved_group or group}


TOOLS = (
    ToolSpec(
        'workflow_schema',
        'Read the complete legal vocabulary: every node type with its seed parameters, the workflow '
        'file shape and the rules. Call this before writing a workflow draft.',
        {'type': 'object', 'properties': {}},
        handler=tool_workflow_schema,
        permission='read:project',
    ),
    ToolSpec(
        'workflow_validate',
        'Check a workflow draft before presenting it: node types, params shape, wires and the '
        'engine’s own run-time validation. Returns every problem by name.',
        {
            'type': 'object',
            'properties': {'workflow': {'type': 'object'}},
            'required': ['workflow'],
        },
        handler=tool_workflow_validate,
        permission='read:project',
    ),
    ToolSpec(
        'workflow_list',
        'List this account’s saved workflows with node counts, labels, size and a broken flag.',
        {'type': 'object', 'properties': {}},
        handler=tool_workflow_list,
        permission='read:project',
    ),
    ToolSpec(
        'workflow_current',
        'Tell which workflow file the user has OPEN right now (file name, run name, unsaved state, '
        'selected node, every node id/type/title and the wires). Call this first when the user says '
        '“当前工作流 / 我打开的这个 / 这个画布”. Never use it to validate a draft or to change a node: '
        'that is workflow_validate, or canvas_add_node / canvas_update_node / canvas_connect.',
        {'type': 'object', 'properties': {'name': {'type': 'string'}, 'node_id': {'type': 'string'}}},
        handler=tool_workflow_current,
        permission='read:project',
    ),
    ToolSpec(
        'workflow_node',
        'Read ONE node of the open (or named) workflow in full: params, upstream/downstream wires, '
        'the declared parameters of its type, and — when a run is given or one exists — its last '
        'status, row count and a 5-row sample of the output.',
        {
            'type': 'object',
            'properties': {
                'node_id': {'type': 'string'},
                'name': {'type': 'string'},
                'run_id': {'type': 'string'},
            },
            'required': ['node_id'],
        },
        handler=tool_workflow_node,
        permission='read:project',
    ),
    ToolSpec(
        'workflow_read',
        'Read one saved workflow file in full (nodes, connections, settings) before editing it.',
        {'type': 'object', 'properties': {'name': {'type': 'string'}}, 'required': ['name']},
        handler=tool_workflow_read,
        permission='read:project',
    ),
    ToolSpec(
        'workflow_update',
        'Replace a saved workflow with a validated draft under the SAME name. Refused if the name '
        'does not exist or the draft is not loadable; prefer a workflow artifact card when the user should apply it.',
        {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'workflow': {'type': 'object'},
                'summary': {'type': 'string'},
            },
            'required': ['name', 'workflow'],
        },
        handler=tool_workflow_update,
        permission='write:project',
    ),
    ToolSpec(
        'workflow_rename',
        'Rename a saved workflow. A name that already exists is refused, never overwritten.',
        {
            'type': 'object',
            'properties': {'name': {'type': 'string'}, 'new_name': {'type': 'string'}},
            'required': ['name', 'new_name'],
        },
        handler=tool_workflow_rename,
        permission='write:project',
    ),
    ToolSpec(
        'workflow_delete',
        'Delete one saved workflow. The deletion is logged.',
        {'type': 'object', 'properties': {'name': {'type': 'string'}}, 'required': ['name']},
        handler=tool_workflow_delete,
        permission='write:project',
    ),
    ToolSpec(
        'workflow_export',
        'Write a project bundle (the workflow plus the datasets and reusable templates it reads) '
        'into this account’s export directory; returns the downloadable file name.',
        {'type': 'object', 'properties': {'name': {'type': 'string'}}, 'required': ['name']},
        handler=tool_workflow_export,
        permission='write:project',
    ),
    ToolSpec(
        'workflow_run',
        'Start a SAVED workflow through the same start path as a scheduled run. Queues when the '
        'server is busy instead of refusing; returns the run id.',
        {'type': 'object', 'properties': {'name': {'type': 'string'}}, 'required': ['name']},
        handler=tool_workflow_run,
        permission='write:project',
    ),
    ToolSpec(
        'workflow_stop',
        'Stop the account’s live run (or the queued one it is waiting behind). Safe to call when '
        'nothing is running; returns idle=true then. Everything already produced is kept.',
        {'type': 'object', 'properties': {}},
        handler=tool_workflow_stop,
        permission='write:project',
    ),
    ToolSpec(
        'export_list',
        'List the account’s exported files grouped by the run/manual folder that owns them; '
        'each group names its folder id and file names.',
        {'type': 'object', 'properties': {}},
        handler=tool_export_list,
        permission='read:project',
    ),
    ToolSpec(
        'export_delete',
        'Delete one exported file by name, optionally narrowed to its group folder. The deletion is logged.',
        {
            'type': 'object',
            'properties': {'name': {'type': 'string'}, 'group': {'type': 'string'}},
            'required': ['name'],
        },
        handler=tool_export_delete,
        permission='write:project',
    ),
)
