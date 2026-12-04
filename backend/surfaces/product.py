"""The product's hand-written operations, registered once for every surface.

The assistant's domain tools already become operations through ``surfaces.tool_operations``. This
module adds the verbs that have no internal tool (a capability catalogue read, a dataset preview
with a bounded row argument, a run console page) and keeps the operation ids natural for a host.
Each handler is a thin read over the service layer.
"""

from __future__ import annotations

from capabilities_kernel import operations
from capabilities_kernel.operations import Operation, OperationError, register


def _capability_list(args: dict, _ctx: dict) -> dict:
    from capabilities_kernel import registry

    wanted = args.get('kind')
    kinds = [wanted] if isinstance(wanted, str) and wanted else list(registry.KINDS[:4])
    rows = []
    for kind in kinds:
        for manifest in registry.manifests(kind):
            identity = manifest.identity
            rows.append(
                {
                    'kind': kind,
                    'id': identity.id,
                    'title_key': identity.title_key,
                    'category': identity.category,
                }
            )
    return {'ok': True, 'capabilities': rows}


def _dataset_preview(args: dict, _ctx: dict) -> dict:
    from runtime import stores

    dataset_id = str(args.get('dataset_id') or '').strip()
    frame = stores.get_dataset_store().get(dataset_id)
    if frame is None:
        raise OperationError('dataset.unknown', f'no dataset {dataset_id!r}', status=404)
    rows = int(args.get('rows') or 5)
    rows = max(1, min(50, rows))
    columns = [str(column) for column in frame.columns]
    return {
        'ok': True,
        'dataset_id': dataset_id,
        'columns': columns,
        'row_count': int(len(frame)),
        'rows': frame.head(rows).fillna('').to_dict('records'),
    }


def _run_log(args: dict, _ctx: dict) -> dict:
    from runtime import stores

    run_id = str(args.get('run_id') or '').strip()
    store = stores.get_run_store()
    if not store.get_run(run_id):
        raise OperationError('run.unknown', f'no run {run_id!r}', status=404)
    limit = max(1, min(5000, int(args.get('limit') or 200)))
    return {
        'ok': True,
        'run_id': run_id,
        **store.read_log(run_id, level=str(args.get('level') or '') or None, limit=limit),
    }


def _operation_audit(args: dict, _ctx: dict) -> dict:
    from services import audit

    limit = max(1, min(200, int(args.get('limit') or 50)))
    rows = audit.tail(
        limit,
        operation=str(args.get('operation') or '').strip(),
        caller=str(args.get('caller') or '').strip(),
    )
    return {'ok': True, 'entries': rows, 'count': len(rows)}


def _declared() -> tuple[Operation, ...]:
    return (
        Operation(
            id='capability.list',
            title='List capabilities',
            description='Nodes, operators, charts and platforms this build can run.',
            input_schema={
                'type': 'object',
                'properties': {'kind': {'type': 'string', 'enum': ['node', 'operator', 'chart', 'platform']}},
            },
            handler=_capability_list,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False},
        ),
        Operation(
            id='dataset.preview',
            title='Preview a dataset',
            description='Columns, row count and the first rows. Use before any heavier read.',
            input_schema={
                'type': 'object',
                'properties': {
                    'dataset_id': {'type': 'string'},
                    'rows': {'type': 'integer', 'minimum': 1, 'maximum': 50, 'default': 5},
                },
                'required': ['dataset_id'],
            },
            handler=_dataset_preview,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False},
            errors=('dataset.unknown',),
        ),
        Operation(
            id='run.log',
            title='Read a run console',
            description='One page of a run console, optionally filtered by level.',
            input_schema={
                'type': 'object',
                'properties': {
                    'run_id': {'type': 'string'},
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 5000, 'default': 200},
                    'level': {'type': 'string', 'enum': ['debug', 'info', 'warning', 'error']},
                },
                'required': ['run_id'],
            },
            handler=_run_log,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False},
            errors=('run.unknown',),
        ),
        Operation(
            id='operation.audit',
            title='Read the operation audit ledger',
            description=(
                'Newest first: what a host or the CLI changed, when, for which account and with which '
                'arguments (secrets redacted). Use it to answer "what did that agent do?" after the fact.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 50},
                    'operation': {'type': 'string'},
                    'caller': {'type': 'string'},
                },
            },
            handler=_operation_audit,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False},
            surface=('mcp', 'cli', 'openapi', 'internal'),
        ),
    )


def register_product_operations() -> None:
    """Idempotent: a tool operation with the same id wins, so a second import changes nothing."""
    for operation in _declared():
        if operations.get(operation.id) is None:
            register(operation)
