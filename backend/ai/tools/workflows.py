"""Saved-workflow management.

Every mutating verb validates BEFORE the write (an unloadable canvas never replaces a working one),
audits one durable line per act, and refuses by name (`workflowNotFound`, `workflowNameTaken`,
`workflowDraftInvalid`). The export shelf lives in ``ai/tools/exports.py``.
"""

import os

from ai.errors import AIError
from ai.tools.shared import audit_tool
from ai.types import ToolSpec


def tool_workflow_schema(_args: dict, _ctx: dict) -> dict:
    """The whole legal vocabulary: node types with seed params, the file shape and the rules."""
    from ai import vocabulary

    return vocabulary.workflow_schema()


def workflow_manager():
    from runtime.stores import get_workflow_manager

    return get_workflow_manager()


def _workflow_name(args: dict, tool: str) -> str:
    name = str((args or {}).get('name') or '').strip()
    if not name:
        raise AIError('ai.toolRefused', kind='bad_request', tool=tool, reason='name is missing')
    return name


def tool_workflow_list(_args: dict, _ctx: dict) -> dict:
    rows = workflow_manager().describe()
    return {'workflows': rows, 'count': len(rows)}


def node_list(payload: dict) -> list:
    """Node rows whatever shape the caller stored them in (the canvas keys drafts by id)."""
    raw = (payload or {}).get('nodes') or []
    if isinstance(raw, dict):
        return [dict(value, id=value.get('id') or key) for key, value in raw.items() if isinstance(value, dict)]
    return [node for node in raw if isinstance(node, dict)]


def wire_list(payload: dict) -> list:
    for key in ('connections', 'edges'):
        rows = (payload or {}).get(key)
        if isinstance(rows, list):
            return [row for row in rows if isinstance(row, dict)]
    return []


def active_payload(name: str = '') -> tuple[str, dict, dict]:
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
        payload = workflow_manager().load(file_name)
        if payload is not None:
            return file_name, payload, state
    if draft:
        return file_name, draft, state
    return file_name, {}, state


def tool_workflow_current(args: dict, _ctx: dict) -> dict:
    """What the user has open right now: the file, the run name and every node on the canvas."""
    name = str((args or {}).get('name') or '')
    file_name, payload, state = active_payload(name)
    if not payload:
        return {
            'open': False,
            'file': '',
            'hint': '没有已打开或已保存的工作流。用 workflow_list 选择，或让用户先打开一个文件。',
        }
    nodes = node_list(payload)
    selected = str((args or {}).get('node_id') or state.get('selected_node') or '')
    manager = workflow_manager()
    saved = bool(file_name) and manager.exists(file_name)
    # The page reports which of the four canvas states it is in; a record written before that field
    # existed still answers from file + dirty, so an old page is not told a state it never had.
    state_key = str(state.get('state') or '')
    if state_key not in ('new', 'unsaved', 'opened', 'edited'):
        state_key = (
            ('edited' if state.get('dirty') else 'opened')
            if file_name
            else ('unsaved' if state.get('dirty') else 'new')
        )
    other = [
        {
            'file': str(row.get('file') or ''),
            'name': str(row.get('name') or ''),
            'state': str(row.get('state') or ''),
            'dirty': bool(row.get('dirty')),
            'nodes': int(row.get('nodes') or 0),
        }
        for row in (state.get('others') or [])
        if isinstance(row, dict)
    ]
    answer = {
        'open': True,
        'file': file_name,
        'name': str(state.get('name') or ''),
        'dirty': bool(state.get('dirty')),
        'state': state_key,
        'saved': saved,
        'params_omitted': True,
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
        'connections': wire_list(payload),
        'settings': payload.get('settings') or {},
    }
    if other:
        # Several windows are open. Answering with this one alone is what let an empty background
        # canvas read as "没有打开的文件" while the user's workflow sat in the other window.
        answer['other_canvases'] = other
    return answer


def tool_workflow_node(args: dict, _ctx: dict) -> dict:
    """One node in full: its params, its wires, its type's declared parameters and last-run output.

    This is the question a canvas reader actually asks ("这个节点配置了什么、连到哪、上次跑出几行"),
    and a workflow LIST cannot answer it. The draft wins over the saved file: an unsaved edit is
    what is on screen.
    """
    node_id = str((args or {}).get('node_id') or (args or {}).get('id') or '').strip()
    if not node_id:
        raise AIError('ai.toolRefused', kind='bad_request', tool='workflow_node', reason='node_id is missing')
    file_name, payload, state = active_payload(str((args or {}).get('name') or ''))
    nodes = node_list(payload)
    node = next((row for row in nodes if str(row.get('id') or '') == node_id), None)
    if node is None:
        raise AIError('ai.workflowNodeNotFound', kind='not_found', node=node_id, name=file_name or '')
    wires = wire_list(payload)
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
    manager = workflow_manager()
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


def tool_workflow_create(args: dict, ctx: dict) -> dict:
    """Write a NEW saved workflow file after the engine accepts it.

    The one failure this must not have is replacing a workflow the user already has: an existing
    name is refused by name, and ``workflow_update`` is the explicit path for changing a file.
    Validation runs BEFORE the write, so an unloadable canvas never becomes a saved file.
    """
    from ai import workflow_draft

    name = _workflow_name(args, 'workflow_create')
    payload = args.get('workflow') if isinstance(args.get('workflow'), dict) else None
    if payload is None:
        raise AIError('ai.toolRefused', kind='bad_request', tool='workflow_create', reason='workflow is missing')
    validation = workflow_draft.validate(payload)
    if not validation.get('ok'):
        problems = list(validation.get('structural') or []) + list(validation.get('engine') or [])
        raise AIError('ai.workflowDraftInvalid', kind='bad_request', detail='; '.join(problems)[:800])
    manager = workflow_manager()
    clean = manager.clean_name(name)
    if manager.exists(clean):
        raise AIError('ai.workflowNameTaken', kind='bad_request', name=clean)
    try:
        path = manager.save(clean, payload)
    except OSError as exc:
        raise AIError('ai.workflowSaveFailed', kind='error', detail=str(exc)[:200]) from exc
    audit_tool('workflow_create', clean, ctx)
    return {
        'ok': True,
        'created': True,
        'name': clean,
        'path': os.path.basename(path),
        'nodes': len(payload.get('nodes') or []),
        'hint': '文件已保存；画布不会自动切换，用户在文件面板打开它即可（载入画布或继续编辑由用户决定）。',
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
    manager = workflow_manager()
    if not manager.exists(name):
        raise AIError('ai.workflowNotFound', kind='not_found', name=name)
    try:
        path = manager.save(manager.clean_name(name), payload)
    except OSError as exc:
        raise AIError('ai.workflowSaveFailed', kind='error', detail=str(exc)[:200]) from exc
    audit_tool('workflow_update', name, ctx)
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
    manager = workflow_manager()
    if not manager.exists(old):
        raise AIError('ai.workflowNotFound', kind='not_found', name=old)
    try:
        renamed = manager.rename(old, new)
    except FileExistsError as exc:
        raise AIError('ai.workflowNameTaken', kind='bad_request', name=manager.clean_name(new)) from exc
    if renamed is None:
        raise AIError('ai.workflowNotFound', kind='not_found', name=old)
    audit_tool('workflow_rename', f'{old} -> {renamed}', ctx)
    return {'ok': True, 'previous': old, 'name': renamed}


def tool_workflow_delete(args: dict, ctx: dict) -> dict:
    """Delete one saved workflow; the act is audited."""
    name = _workflow_name(args, 'workflow_delete')
    manager = workflow_manager()
    if not manager.exists(name):
        raise AIError('ai.workflowNotFound', kind='not_found', name=name)
    manager.delete(name)
    audit_tool('workflow_delete', name, ctx)
    return {'ok': True, 'deleted': manager.clean_name(name)}


def tool_workflow_export(args: dict, ctx: dict) -> dict:
    """Write a project bundle (workflow + its datasets/templates) into this account's exports."""
    from runtime import paths

    from services.exports.writer import save_bytes
    from services.workflows.bundle import build_bundle

    name = _workflow_name(args, 'workflow_export')
    manager = workflow_manager()
    if not manager.exists(name):
        raise AIError('ai.workflowNotFound', kind='not_found', name=name)
    try:
        payload, filename, warnings = build_bundle([name], workflow_manager=manager)
        saved = save_bytes(paths.active().export_dir, filename, payload)
    except AIError:
        raise
    except Exception as exc:
        raise AIError('ai.exportSaveFailed', kind='error', detail=str(exc)[:300]) from exc
    audit_tool('workflow_export', f'{name} -> {saved["name"]}', ctx)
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
    manager = workflow_manager()
    if not manager.exists(name):
        raise AIError('ai.workflowNotFound', kind='not_found', name=name)
    answer = start_scheduled_run({'workflow': name, 'name': name, 'lang': get_lang()}, manual=True)
    if not answer.get('ok'):
        raise AIError('ai.workflowRunFailed', kind='error', name=name, detail=str(answer.get('error') or '')[:300])
    audit_tool('workflow_run', name, ctx)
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
    audit_tool('workflow_stop', 'current run', ctx)
    return body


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
        'workflow_list',
        'List this account’s saved workflows with node counts, labels, size and a broken flag.',
        {'type': 'object', 'properties': {}},
        handler=tool_workflow_list,
        permission='read:project',
    ),
    ToolSpec(
        'workflow_current',
        'Tell which workflow file the user has OPEN right now (file name, run name, unsaved state, '
        'selected node, every node id/type/title and the wires — node rows carry NO params '
        '(`params_omitted: true`). `state` says which canvas it is: new (empty, never saved), '
        'unsaved (no file yet — a new canvas after edits or an AI draft that was loaded), opened '
        '(a saved file, untouched) or edited (a saved file with unsaved edits). Call this first when '
        'the user says “当前工作流 / 我打开的这个 / 这个画布”, and call it AGAIN for every new question '
        'about the open file’s state: a result from an earlier turn describes the canvas as it was '
        'then, so answering a later “现在是什么状态” from it can be wrong. `other_canvases` names '
        'OTHER windows/tabs that still report a canvas — tell the user about them instead of claiming '
        'this is the only canvas open. Never use it to validate a draft or to change a node: that is '
        'workflow_validate (omit its body to check this canvas), or canvas_add_node / '
        'canvas_update_node / canvas_connect.',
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
        'workflow_create',
        'Create a NEW saved workflow file. Refused if the name already exists (use workflow_update '
        'to change a file, or workflow_rename to keep both). The draft is validated first; the open '
        'canvas is NOT replaced — the user opens the file when they want it.',
        {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'workflow': {'type': 'object'},
                'summary': {'type': 'string'},
            },
            'required': ['name', 'workflow'],
        },
        handler=tool_workflow_create,
        permission='write:project',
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
)
