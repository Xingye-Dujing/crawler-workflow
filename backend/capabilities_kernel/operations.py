"""One capability declaration, projected onto every surface (ADR-009).

An operation is the unit an external agent, the CLI and the built-in assistant all call. It is
deliberately smaller than a node or an internal tool: an operation says what a caller may ask for,
what it costs in permissions, and which JSON shapes go in and out. The projections (MCP tool, CLI
command, OpenAPI path, skill paragraph) are generated from these fields — none of them is allowed to
carry a second description.

The registry imports only the standard library. A handler may import services lazily; that keeps
``cixi --help`` and ``tools/list`` fast, and keeps the registry usable before pandas/Flask exist.
"""

from __future__ import annotations

import contextlib
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field

#: One durable line per mutating call, to the same logger the domain writes its own audit lines to.
_AUDIT = logging.getLogger('ai.auditLog')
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
        }


_REGISTRY: dict[str, Operation] = {}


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
    """Call one operation and file an audit line for a mutation (a read is not an event).

    An audit failure never changes the operation's answer: the log is evidence, not a gate.
    """
    result = operation.handler(args, ctx or {})
    if not operation.annotations.get('readOnlyHint'):
        with contextlib.suppress(Exception):  # a logger that cannot write must not fail the write it described
            _AUDIT.info(
                'operation=%s caller=%s account=%s dry_run=%s args=[%s]',
                operation.id,
                str((ctx or {}).get('caller') or ''),
                str((ctx or {}).get('account') or ''),
                bool((args or {}).get('dry_run')),
                audit_summary(args),
            )
    return result


def reset_for_tests() -> None:
    """Drop every registration; a test registers only the operations it means to exercise."""
    _REGISTRY.clear()
