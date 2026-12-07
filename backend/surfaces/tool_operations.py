"""Expose the assistant's domain tools through the operation registry.

This is the bridge that keeps P12 honest: the same handlers the built-in assistant calls become
MCP/CLI operations with a stable grouped id, so an external host does not need a second description
or a second execution path. The names are chosen to preserve the MCP tool names existing clients
already use (``dataset_peek``, ``workflow_run``, ``canvas_add_node``); only the four tools whose
names had no group prefix are regrouped (``list_datasets`` -> ``dataset_list``).
"""

from __future__ import annotations

from capabilities_kernel import operations
from capabilities_kernel.operations import Operation, OperationError, register

#: Tools whose name has no ``group_verb`` shape, or whose group would read wrong after a split.
GROUPS = {
    'ai_coverage': ('coverage', 'read'),
    'app_errors': ('app', 'errors'),
    'apply_codebook': ('codebook', 'apply'),
    'apply_node_result': ('node_result', 'apply'),
    'list_datasets': ('dataset', 'list'),
    'list_runs': ('run', 'list'),
    'fetch_url': ('web', 'fetch'),
    'models_catalog': ('model', 'catalog'),
    'request_dataset_access': ('dataset', 'request_access'),
    'rerun_node': ('run', 'rerun_node'),
}

#: Tools that mutate or spend, so a host must not treat them as a free read.
MUTATING = frozenset(
    {
        'apply_codebook',
        'apply_node_result',
        'browser_act',
        'browser_collect',
        'canvas_add_node',
        'canvas_connect',
        'canvas_disconnect',
        'canvas_remove_node',
        'canvas_update_node',
        'export_delete',
        'model_infer',
        'model_rerank',
        'request_dataset_access',
        'rerun_node',
        'run_cmd',
        'scholar_collect',
        'workflow_delete',
        'workflow_export',
        'workflow_rename',
        'workflow_run',
        'workflow_stop',
        'workflow_update',
        'todo_delete',
        'knowledge_delete',
        'git_push',
        'git_discard',
        'git_amend',
    }
)


#: Tools the owner must consent to, one call at a time: they spend a real account/credits or destroy
#: recorded work. Canvas edits and renames are reversible and stay free, so a host can still draw —
#: gating those would make the canvas unusable from Codex and protect nothing.
APPROVAL = frozenset(
    {
        'apply_codebook',  # rewrites coding columns the user may have edited
        'apply_node_result',  # adopts a stored run's rows over the current canvas
        'browser_act',  # a click can submit something under the user's own saved login
        'browser_collect',  # writes a new dataset from pages it read
        'export_delete',  # deletes deliverables
        'request_dataset_access',  # hands a dataset's rows to the caller
        'rerun_node',  # drops a node's rows and its dedupe claims, then re-runs
        'scholar_collect',  # writes a new dataset from what the web answered
        'workflow_delete',  # deletes a canvas file
        'workflow_run',  # starts a real crawl/analysis run: accounts, sites, money
        'todo_delete',  # removes the user's own list item for good
        'knowledge_delete',  # removes a note the user may have spent real effort on
        'git_push',  # publishes work to a remote
        'git_discard',  # destroys uncommitted changes
        'git_amend',  # rewrites history
    }
)


def _operation_id(tool_name: str) -> str:
    if tool_name in GROUPS:
        group, verb = GROUPS[tool_name]
        return f'{group}.{verb}'
    group, _, verb = tool_name.partition('_')
    return f'{group}.{verb}' if verb else f'tool.{tool_name}'


def _handler(tool_name: str):
    def call(args: dict, ctx: dict) -> dict:
        from ai.errors import AIError
        from ai.tools import TOOLS

        spec = TOOLS.get(tool_name)
        if spec is None:
            raise OperationError('tool.unknown', f'unknown tool {tool_name!r}', status=404)
        try:
            return spec.handler(args or {}, ctx or {})
        except AIError as exc:
            raise OperationError(exc.key, exc.localized(), status=400) from exc

    return call


def _annotations(tool_name: str, permission: str) -> dict:
    read_only = str(permission).startswith('read')
    return {
        'readOnlyHint': read_only,
        'destructiveHint': not read_only and tool_name in MUTATING,
        'idempotentHint': read_only,
        'openWorldHint': str(permission) in ('read:code', 'read:web', 'write:web', 'exec:command'),
    }


def register_tool_operations() -> None:
    """Idempotent: the assistant's registry is registered once per process."""
    from ai.tools import TOOLS
    from ai.tools.policy import CONTROL_TOOLS

    for tool_name in sorted(TOOLS):
        if tool_name in CONTROL_TOOLS:
            continue
        spec = TOOLS[tool_name]
        if spec is None or bool(getattr(spec, 'control', False)):
            continue
        operation_id = _operation_id(tool_name)
        if operations.get(operation_id) is not None:
            # A product operation with a hand-written handler wins over the generic wrapper.
            continue
        register(
            Operation(
                id=operation_id,
                title=tool_name.replace('_', ' ').title(),
                description=str(getattr(spec, 'description', '') or ''),
                input_schema=getattr(spec, 'parameters', None) or {'type': 'object', 'properties': {}},
                handler=_handler(tool_name),
                output_schema={'type': 'object'},
                annotations=_annotations(tool_name, getattr(spec, 'permission', 'read:project')),
                permissions=(str(getattr(spec, 'permission', 'read:project')),),
                approval=tool_name in APPROVAL,
            )
        )
