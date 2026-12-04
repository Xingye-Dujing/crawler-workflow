"""The product's operations, registered once for every surface.

Each handler is a thin read over the service layer. They live here rather than in the kernel so the
kernel stays domain-free; the handler imports the service it needs, which keeps ``cixi --help``
fast and keeps the registry importable before pandas or Flask exist.
"""

from __future__ import annotations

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


def _workflow_validate(args: dict, _ctx: dict) -> dict:
    from engine.workflow import WorkflowEngine, effective_workflow
    from services.runs.payload import workflow_shape_error

    workflow = args.get('workflow')
    if not isinstance(workflow, dict):
        raise OperationError('workflow.invalid', 'workflow must be a JSON object')
    shape_error = workflow_shape_error({'workflow': workflow})
    if shape_error:
        return {'ok': False, 'shape_error': shape_error, 'entries': []}
    entries = WorkflowEngine(effective_workflow(workflow)).validate_detailed()
    errors = [entry for entry in entries if entry.get('severity') == 'error']
    return {'ok': not errors, 'shape_error': '', 'entries': entries}


def _run_status(args: dict, _ctx: dict) -> dict:
    from runtime import stores

    run_id = str(args.get('run_id') or '').strip()
    store = stores.get_run_store()
    run = store.get_run(run_id)
    if not run:
        raise OperationError('run.unknown', f'no run {run_id!r}', status=404)
    nodes = store.node_statuses(run_id)
    return {
        'ok': True,
        'run': run,
        'nodes': [{'node_id': node_id, **status} for node_id, status in sorted(nodes.items())],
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


def register_product_operations() -> None:
    """Idempotent: importing this module twice must not raise a duplicate-id error."""
    from capabilities_kernel import operations

    if operations.get('capability.list'):
        return
    register(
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
            errors=(),
        )
    )
    register(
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
        )
    )
    register(
        Operation(
            id='workflow.validate',
            title='Validate a workflow',
            description='Run the engine gate on a workflow JSON object before running it.',
            input_schema={
                'type': 'object',
                'properties': {'workflow': {'type': 'object'}},
                'required': ['workflow'],
            },
            handler=_workflow_validate,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False},
            errors=('workflow.invalid',),
        )
    )
    register(
        Operation(
            id='run.status',
            title='Read a run',
            description='One run record with every node status and row count.',
            input_schema={
                'type': 'object',
                'properties': {'run_id': {'type': 'string'}},
                'required': ['run_id'],
            },
            handler=_run_status,
            output_schema={'type': 'object'},
            annotations={'readOnlyHint': True, 'idempotentHint': True, 'openWorldHint': False},
            errors=('run.unknown',),
        )
    )
    register(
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
        )
    )


register_product_operations()
