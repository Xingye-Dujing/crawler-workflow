"""Check the canvas the user has open, or a draft, against the same Run gate the button uses.

Split out of ``workflows.py`` when that module crossed the 600-line ceiling. The body-less call is
the one that matters: ``workflow_current`` returns node identity only (no params), and a model that
validated that echo reported every node as "missing a required field" while the user's canvas passed
the gate. This module validates what is actually on screen instead.
"""

from ai.errors import AIError
from ai.tools import workflows as _workflows
from ai.types import ToolSpec


def _node_ids(payload: dict) -> set[str]:
    return {str(node.get('id') or '') for node in _workflows._node_list(payload) if str(node.get('id') or '')}


def _current_echo(payload: dict, active: dict) -> bool:
    """``workflow_current``'s node list echoed back: the same ids, and no node carries params.

    Those rows are identity only by design; validating that echo reported every node as missing a
    required field while the canvas passed the Run gate.
    """
    if not active or _node_ids(payload) != _node_ids(active):
        return False
    return not any(
        node.get('params') for node in _workflows._node_list(payload) if isinstance(node.get('params'), dict)
    )


def _canvas_answer(payload: dict, file_name: str, substituted: bool) -> dict:
    from ai import workflow_draft

    answer = workflow_draft.validate(payload)
    answer.update(
        {
            'source': 'canvas',
            'file': file_name,
            'hint': (
                '传入的 workflow 来自 workflow_current（节点不含 params），已改为校验当前打开的画布，与 Run 同源。'
                if substituted
                else '校验的是用户当前打开的画布（已保存文件或未保存草稿），与 Run 按钮同一份数据。'
            ),
        }
    )
    return answer


def tool_workflow_validate(args: dict, _ctx: dict) -> dict:
    """Check a draft the model wrote, or the canvas the user has open.

    Omit the body for the canvas: the saved file or its unsaved draft, exactly the payload the Run
    gate reads. A body whose ids match the open canvas but carry no params is that canvas echoed
    back through ``workflow_current`` (identity only) — validating it is a guaranteed false negative,
    so the open canvas is checked instead and the answer says why.
    """
    from ai import workflow_draft

    body = args.get('workflow') if isinstance(args.get('workflow'), dict) else args.get('payload')
    name = str((args or {}).get('name') or '').strip()
    payload = body if isinstance(body, dict) and body else None
    substituted = False
    if payload is not None and not name:
        _file, active, _state = _workflows._active_payload('')
        if _current_echo(payload, active):
            payload, substituted = None, True
        else:
            named = str(payload.get('name') or '').strip()
            manager = _workflows._workflow_manager()
            loaded = manager.load(named) if named and manager.exists(named) else None
            if loaded and _current_echo(payload, loaded):
                payload, name, substituted = None, named, True
    if payload is None:
        file_name, payload, _state = _workflows._active_payload(name)
        if not payload:
            if name:
                raise AIError('ai.workflowNotFound', kind='not_found', name=name)
            raise AIError('ai.toolRefused', kind='bad_request', tool='workflow_validate', reason='nothing is open')
        return _canvas_answer(payload, file_name, substituted)
    answer = workflow_draft.validate(payload)
    answer.update(
        {
            'source': 'payload',
            'hint': (
                '校验的是你传入的草稿；检查当前画布请省略 workflow（或传 name=已保存文件名）。'
                'workflow_current 的节点不含 params。'
            ),
        }
    )
    return answer


TOOLS = (
    ToolSpec(
        'workflow_validate',
        'Check a workflow before it runs: node types, params shape, wires and the engine’s own Run '
        'gate. OMIT `workflow` to check the canvas the user has open (the saved file or its unsaved '
        'draft — the same payload the Run button checks); never rebuild that canvas from '
        'workflow_current’s node list, which carries no params and makes every node look empty. Pass '
        '`name` for one saved file, or `workflow` for a draft you wrote.',
        {
            'type': 'object',
            'properties': {'workflow': {'type': 'object'}, 'name': {'type': 'string'}},
        },
        handler=tool_workflow_validate,
        permission='read:project',
    ),
)
