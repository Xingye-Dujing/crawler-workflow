"""One capability declaration, projected onto every surface (ADR-009).

An operation is the unit an external agent, the CLI and the built-in assistant all call. It is
deliberately smaller than a node or an internal tool: an operation says what a caller may ask for,
what it costs in permissions, and which JSON shapes go in and out. The projections (MCP tool, CLI
command, OpenAPI path, skill paragraph) are generated from these fields — none of them is allowed to
carry a second description.

The registry imports only the standard library. A handler may import services lazily; that keeps
``cixi --help`` and ``tools/list`` fast, and keeps the registry usable before pandas/Flask exist. The
same rule covers :func:`run`'s two call-time helpers (the audit ledger and the approval store): they
are imported where they are used, never when the catalog is read.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field

_SECRET = re.compile(r'(api[_-]?key|token|password|secret|authorization)', re.I)

#: ``group.verb``. A stable id is a public name: renaming it is a breaking change for every host.
_ID = re.compile(r'^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$')

#: The surfaces an operation is projected onto. ``internal`` means "the built-in assistant may call
#: it, but it is not a public tool"; a public operation must name at least one external surface.
SURFACES = ('mcp', 'cli', 'openapi', 'internal')


class OperationError(ValueError):
    """A named refusal: ``code`` is stable, ``message`` is for the caller."""

    def __init__(self, code: str, message: str = '', *, status: int = 400):
        self.code = str(code)
        self.message = str(message or code)
        self.status = int(status)
        super().__init__(self.message)


@dataclass(frozen=True)
class Operation:
    """One callable capability, described once."""

    id: str
    title: str
    description: str
    input_schema: dict
    handler: Callable[[dict, dict], dict]
    output_schema: dict = field(default_factory=dict)
    annotations: dict = field(default_factory=dict)
    permissions: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    surface: tuple[str, ...] = ('mcp', 'cli', 'openapi')
    examples: tuple[dict, ...] = ()
    #: A mutating operation may preview its effect; the handler reads ``args['dry_run']`` and writes
    #: nothing. The CLI adds ``--dry-run`` and MCP injects the property only when this is true.
    dry_run: bool = False
    #: A human must consent to THIS call: it spends an account/credits or destroys recorded work.
    #: ``cixi --yes`` (the owner's shell), the assistant's ``request_approval`` card, or a local grant
    #: bound to the arguments (``services.approvals``) carries that consent; nothing else does.
    approval: bool = False

    @property
    def group(self) -> str:
        return self.id.split('.', 1)[0]

    @property
    def verb(self) -> str:
        return self.id.split('.', 1)[1]

    def problems(self) -> list[str]:
        """Structural defects, named by field; an empty list means the declaration is usable."""
        found = []
        if not _ID.match(self.id):
            found.append(f'{self.id}: id must be group.verb in lower snake_case')
        if not self.title.strip():
            found.append(f'{self.id}: title is empty')
        if not self.description.strip():
            found.append(f'{self.id}: description is empty')
        if not isinstance(self.input_schema, dict) or self.input_schema.get('type') != 'object':
            found.append(f'{self.id}: input_schema must be a JSON object schema')
        if not callable(self.handler):
            found.append(f'{self.id}: handler is not callable')
        unknown = set(self.surface) - set(SURFACES)
        if unknown:
            found.append(f'{self.id}: unknown surface {sorted(unknown)}')
        if not self.surface:
            found.append(f'{self.id}: declares no surface')
        for flag in ('readOnlyHint', 'destructiveHint', 'idempotentHint', 'openWorldHint'):
            if flag in self.annotations and not isinstance(self.annotations[flag], bool):
                found.append(f'{self.id}: annotation {flag} must be a bool')
        if self.approval and self.annotations.get('readOnlyHint'):
            found.append(f'{self.id}: a read-only operation cannot require approval')
        return found

    def tool(self) -> dict:
        """The MCP ``tools/list`` entry, identical to what the handler receives."""
        schema = self.input_schema
        if self.dry_run:
            properties = dict(schema.get('properties') or {})
            properties['dry_run'] = {'type': 'boolean', 'default': False}
            schema = {**schema, 'properties': properties}
        return {
            'name': self.id.replace('.', '_'),
            'title': self.title,
            'description': self.description,
            'inputSchema': schema,
            'outputSchema': self.output_schema or {'type': 'object'},
            'annotations': dict(self.annotations),
        }

    def public(self) -> dict:
        """The catalog row a CLI/OpenAPI/UI renders."""
        return {
            'id': self.id,
            'title': self.title,
            'description': self.description,
            'input_schema': self.input_schema,
            'output_schema': self.output_schema,
            'annotations': dict(self.annotations),
            'permissions': list(self.permissions),
            'errors': list(self.errors),
            'surface': list(self.surface),
            'examples': [dict(item) for item in self.examples],
            'dry_run': self.dry_run,
            'approval': self.approval,
        }


_REGISTRY: dict[str, Operation] = {}

#: One optional policy hook, installed by the panel host: it answers a refusal for an operation
#: whose panel is disabled for the calling account. The kernel stays standard-library only; the
#: product installs the callable at boot, and every surface (CLI/MCP/HTTP/panel) passes through it.
_ACCESS_GATE = None


def set_access_gate(gate) -> None:
    """Install (or clear, with ``None``) the panel-ownership policy."""
    global _ACCESS_GATE
    _ACCESS_GATE = gate if callable(gate) else None


def _access_refusal(operation: Operation, args: dict, ctx: dict) -> str:
    if _ACCESS_GATE is None:
        return ''
    return str(_ACCESS_GATE(operation, args, ctx) or '')


def register(operation: Operation) -> Operation:
    """Add one operation; a duplicate or malformed declaration is refused by name."""
    problems = operation.problems()
    if problems:
        raise ValueError('; '.join(problems))
    if operation.id in _REGISTRY:
        raise ValueError(f'duplicate operation {operation.id!r}')
    _REGISTRY[operation.id] = operation
    return operation


def all_operations() -> tuple[Operation, ...]:
    return tuple(_REGISTRY[key] for key in sorted(_REGISTRY))


def get(operation_id: str) -> Operation | None:
    return _REGISTRY.get(str(operation_id or ''))


def by_tool_name(tool_name: str) -> Operation | None:
    """The operation whose MCP tool name is *tool_name* (``dataset.peek`` → ``dataset_peek``)."""
    wanted = str(tool_name or '')
    return next((op for op in all_operations() if op.id.replace('.', '_') == wanted), None)


def public_catalog() -> list[dict]:
    return [operation.public() for operation in all_operations()]


def mcp_tools() -> list[dict]:
    return [operation.tool() for operation in all_operations() if 'mcp' in operation.surface]


def catalog_problems() -> list[str]:
    return [problem for operation in all_operations() for problem in operation.problems()]


def audit_summary(args: dict) -> str:
    """One bounded, redacted argument summary for the audit line."""
    kept = []
    for key in sorted(args or {}):
        if str(key) == 'dry_run':
            continue
        value = args[key]
        if _SECRET.search(str(key)):
            kept.append(f'{key}=***')
        else:
            kept.append(f'{key}={str(value)[:120]}')
    return ', '.join(kept)


def run(operation: Operation, args: dict, ctx: dict) -> dict:
    """Call one operation, asking for consent when it spends or destroys, and file the audit row.

    The gate lives HERE, not in a surface: the CLI, MCP, HTTP and anything added later reach the same
    handler, so none of them can forget it. Consent arrives as ``ctx['approved']`` (the CLI's ``--yes``,
    already given in the owner's own shell) or as a live grant bound to this call's digest
    (``services.approvals``); the refusal names that digest so the host can ask the owner for it.
    """
    ctx = ctx if isinstance(ctx, dict) else {}
    args = args if isinstance(args, dict) else {}
    try:
        refusal = _boundary_refusal(operation, ctx)
        if refusal:
            raise OperationError('project.forbidden', refusal, status=403)
        refusal = _access_refusal(operation, args, ctx)
        if refusal:
            raise OperationError('panel.disabled', refusal, status=403)
        if operation.approval and not _consented(operation, args, ctx):
            raise OperationError('approval.required', _approval_text(operation, args), status=409)
        result = operation.handler(args, ctx)
    except OperationError as exc:
        _file(operation, args, ctx, exc.code)
        raise
    except Exception:
        _file(operation, args, ctx, 'error')
        raise
    _file(operation, args, ctx, 'ok', result)
    return result


def _boundary_refusal(operation: Operation, ctx: dict) -> str:
    """An open project may restrict which operation groups an EXTERNAL host may call."""
    from services.projects.store import external_refusal

    return external_refusal(operation.id, operation.group, str(ctx.get('caller') or ''))


def _consented(operation: Operation, args: dict, ctx: dict) -> bool:
    """Whether this call carries a human's consent: given inline, or granted for exactly this call."""
    if ctx.get('approved') is True:
        return True
    from services import approvals

    return approvals.consume(approvals.digest(operation.id, args))


def _approval_text(operation: Operation, args: dict) -> str:
    from services import approvals

    return (
        f'{operation.id} changes or spends real work and needs the owner to consent. Ask them to run '
        f'`cixi approval grant {approvals.digest(operation.id, args)}` on this machine, then retry the '
        'same call unchanged — the grant covers this operation and these arguments only, once.'
    )


def _file(operation: Operation, args: dict, ctx: dict, result: str, payload=None) -> None:
    """One audit row for a mutation (a read is not an event, and a dry run says so)."""
    if operation.annotations.get('readOnlyHint'):
        return
    from services import audit

    audit.record(
        operation.id,
        caller=str(ctx.get('caller') or ''),
        account=str(ctx.get('account') or ''),
        dry_run=bool(args.get('dry_run')),
        args_summary=audit_summary(args),
        result=result,
        run_id=str(payload.get('run_id') or '') if isinstance(payload, dict) else '',
    )


def reset_for_tests() -> None:
    """Drop every registration; a test registers only the operations it means to exercise."""
    global _ACCESS_GATE
    _REGISTRY.clear()
    _ACCESS_GATE = None
