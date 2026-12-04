"""Project operations: init/status plus workflow read/write with a revision.

They are registered on the same operation registry as everything else, so the CLI and the MCP server
get them without a second description.
"""

from __future__ import annotations

from capabilities_kernel import operations
from capabilities_kernel.operations import Operation, OperationError, register

from services.projects.store import Project, ProjectError

PROJECT_SCHEMA = {
    'type': 'object',
    'properties': {'project': {'type': 'string'}},
    'required': ['project'],
}
#: A read that answers about the OPEN project when no root is named — where am I, what may a host do.
OPEN_PROJECT_SCHEMA = {
    'type': 'object',
    'properties': {'project': {'type': 'string', 'description': 'Defaults to the open project.'}},
}


def _project(args: dict) -> Project:
    raw = str(args.get('project') or '').strip()
    if not raw:
        from services.projects.store import active_project

        opened = active_project()
        if opened is None:
            raise OperationError('project.unknown', 'no project is open; pass a project root', status=404)
        return opened
    try:
        return Project(raw)
    except ProjectError as exc:
        raise OperationError(exc.code, exc.message, status=exc.status) from exc


def _wrap(call):
    """Translate a project refusal into the operation layer's named refusal."""
    try:
        return call()
    except ProjectError as exc:
        raise OperationError(exc.code, exc.message, status=exc.status) from exc


def _known_groups() -> list[str]:
    """Every operation group this build has, sorted — the boundary's vocabulary."""
    return sorted({operation.group for operation in operations.all_operations()})


def _checked_groups(value) -> list[str]:
    """A boundary as the registry can enforce it: unknown or empty names are refused by name.

    A typo would silently deny a group the owner meant to allow (or allow none at all), so the
    write answers the legal vocabulary instead of storing a promise nothing can keep.
    """
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(group, str) for group in value):
        raise OperationError('project.invalid', 'allowed_groups must be a list of strings')
    groups = [str(group).strip() for group in value if str(group).strip()]
    known = _known_groups()
    unknown = sorted(set(groups) - set(known))
    if unknown:
        raise OperationError(
            'project.groupUnknown',
            f'unknown operation group(s) {", ".join(unknown)}; this build has: {", ".join(known)}',
        )
    return groups


def _init(args: dict, _ctx: dict) -> dict:
    project = _project(args)
    groups = _checked_groups(args.get('allowed_groups'))
    meta = _wrap(lambda: project.init(str(args.get('name') or ''), allowed_groups=groups))
    return {'ok': True, 'root': str(project.root), 'name': str(meta.get('name') or '')}


def _policy(args: dict, _ctx: dict) -> dict:
    if not str(args.get('project') or '').strip():
        from services.projects.store import active_project

        opened = active_project()
        if opened is None:
            # No project, no boundary: the assistant learns that instead of an error.
            return {'ok': True, 'active': False, 'allowed_groups': [], 'groups': _known_groups()}
        policy = _wrap(opened.policy)
        return {
            'ok': True,
            'active': True,
            'root': str(opened.root),
            'allowed_groups': list(policy['allowed_groups']),
            'groups': _known_groups(),
        }
    project = _project(args)
    policy = _wrap(project.policy)
    return {
        'ok': True,
        'root': str(project.root),
        'allowed_groups': list(policy['allowed_groups']),
        'groups': _known_groups(),
    }


def _policy_write(args: dict, _ctx: dict) -> dict:
    project = _project(args)
    groups = _checked_groups(args.get('allowed_groups'))
    policy = _wrap(lambda: project.set_policy(groups))
    return {'ok': True, 'root': str(project.root), 'allowed_groups': list(policy['allowed_groups'])}


def _status(args: dict, _ctx: dict) -> dict:
    if not str(args.get('project') or '').strip():
        from services.projects.store import active_project

        opened = active_project()
        if opened is None:
            # "Which project am I in?" has an answer — none — and it is not a refusal.
            return {'ok': True, 'active': False}
        return {'ok': True, 'active': True, **_wrap(opened.status)}
    return _wrap(_project(args).status)


def _open(args: dict, _ctx: dict) -> dict:
    from services.projects.store import bind

    root = str(args.get('project') or '')
    bound = _wrap(lambda: bind(root))
    return {'ok': True, 'root': str(bound.root), **bound.status()}


def _close(_args: dict, _ctx: dict) -> dict:
    from services.projects.store import unbind

    _wrap(unbind)
    return {'ok': True, 'active': False}


def _workflow_list(args: dict, _ctx: dict) -> dict:
    return {'ok': True, 'workflows': _wrap(_project(args).workflow_list)}


def _workflow_read(args: dict, _ctx: dict) -> dict:
    found = _wrap(lambda: _project(args).workflow_read(str(args.get('name') or '')))
    return {'ok': True, 'name': str(args.get('name') or ''), **found}


def _workflow_write(args: dict, _ctx: dict) -> dict:
    project = _project(args)
    if args.get('dry_run'):
        preview = _wrap(
            lambda: project.workflow_preview(str(args.get('name') or ''), str(args.get('expected_revision') or ''))
        )
        return {'ok': True, 'dry_run': True, **preview}
    written = _wrap(
        lambda: project.workflow_write(
            str(args.get('name') or ''),
            args.get('workflow'),
            str(args.get('expected_revision') or ''),
        )
    )
    return {'ok': True, **written}


def _declared() -> tuple[Operation, ...]:
    read = {'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False}
    return (
        Operation(
            id='project.init',
            title='Create or open a project',
            description=(
                'Create .cixi/ in a directory (workflows, datasets, runs, exports), or return the existing one. '
                'allowed_groups writes the boundary an external host is held to; the owner is never limited.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'project': {'type': 'string'},
                    'name': {'type': 'string'},
                    'allowed_groups': {
                        'type': 'array',
                        'items': {'type': 'string'},
                        'description': 'Operation groups a host may use, e.g. dataset, run, workflow. Empty = all.',
                    },
                },
                'required': ['project'],
            },
            handler=_init,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': False, 'destructiveHint': False, 'openWorldHint': False},
            errors=('project.exists', 'project.invalid'),
        ),
        Operation(
            id='project.status',
            title='Read project status',
            description=(
                'Project name, workflow/dataset/run/export counts. Defaults to the open project; pass a '
                'root to ask about another one.'
            ),
            input_schema=OPEN_PROJECT_SCHEMA,
            handler=_status,
            output_schema={'type': 'object'},
            annotations=read,
            errors=('project.unknown', 'project.invalid'),
            surface=('mcp', 'cli', 'openapi', 'internal'),
        ),
        Operation(
            id='project.policy',
            title='Read the project’s agent boundary',
            description=(
                'Which operation groups an external host may use in this project, plus this build’s full '
                'group vocabulary. Empty means unrestricted; the owner is never limited. Defaults to the '
                'open project.'
            ),
            input_schema=OPEN_PROJECT_SCHEMA,
            handler=_policy,
            output_schema={'type': 'object'},
            annotations=read,
            errors=('project.unknown', 'project.invalid'),
            surface=('mcp', 'cli', 'openapi', 'internal'),
        ),
        Operation(
            id='project.policy_write',
            title='Set the project’s agent boundary',
            description=(
                'Replace the groups a host may use. An empty list removes the boundary. The owner’s own '
                'CLI and panel are never limited by it; a host under a boundary may not call this.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'project': {'type': 'string'},
                    'allowed_groups': {
                        'type': 'array',
                        'items': {'type': 'string'},
                        'description': 'Groups from project.policy; [] removes the boundary.',
                    },
                },
                'required': ['project', 'allowed_groups'],
            },
            handler=_policy_write,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': False, 'destructiveHint': False, 'openWorldHint': False},
            errors=('project.unknown', 'project.invalid', 'project.groupUnknown'),
        ),
        Operation(
            id='project.open',
            title='Open a project for the canvas',
            description=(
                'Bind the canvas, the run ledger and the export folder to this .cixi/ project until '
                'project.close. Refused while a run is live or queued.'
            ),
            input_schema=PROJECT_SCHEMA,
            handler=_open,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': False, 'destructiveHint': False, 'openWorldHint': False},
            errors=('project.unknown', 'project.invalid', 'project.busy'),
        ),
        Operation(
            id='project.close',
            title='Close the active project',
            description='Return the canvas, run ledger and exports to the account tree. Refused while a run is live.',
            input_schema={'type': 'object', 'properties': {}},
            handler=_close,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': False, 'destructiveHint': False, 'openWorldHint': False},
            errors=('project.busy',),
        ),
        Operation(
            id='project.workflow_list',
            title='List project workflows',
            description='Workflow files in the project with the revision each one currently has.',
            input_schema=PROJECT_SCHEMA,
            handler=_workflow_list,
            output_schema={'type': 'object'},
            annotations=read,
            errors=('project.unknown',),
        ),
        Operation(
            id='project.workflow_read',
            title='Read a project workflow',
            description='One workflow file and its revision; pass the revision back when writing.',
            input_schema={
                'type': 'object',
                'properties': {'project': {'type': 'string'}, 'name': {'type': 'string'}},
                'required': ['project', 'name'],
            },
            handler=_workflow_read,
            output_schema={'type': 'object'},
            annotations=read,
            errors=('project.unknown', 'workflow.unknown'),
        ),
        Operation(
            id='project.workflow_write',
            title='Write a project workflow',
            description=(
                'Replace a workflow file only if its revision still matches; empty expected_revision creates it.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'project': {'type': 'string'},
                    'name': {'type': 'string'},
                    'workflow': {'type': 'object'},
                    'expected_revision': {'type': 'string', 'default': ''},
                },
                'required': ['project', 'name', 'workflow'],
            },
            handler=_workflow_write,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': False, 'destructiveHint': True, 'openWorldHint': False},
            errors=('project.unknown', 'workflow.invalid', 'workflow.revision_conflict'),
            dry_run=True,
        ),
    )


def register_project_operations() -> None:
    """Idempotent: an earlier registration of the same id wins."""
    for operation in _declared():
        if operations.get(operation.id) is None:
            register(operation)
