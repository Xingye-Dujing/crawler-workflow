"""The academic verbs that execute a pipeline: analysis, chart, bibliometrics, paper.

The assistant's domain tools read; these five *run* something over a stored table and produce a
new artifact, which is why they are hand-written operations instead of wrappers over
``ai.tools``. Each handler is the same service call the panel's route makes:

* ``analysis.run`` → ``services.analysis.direct`` (the ``/api/analysis/run`` door);
* ``chart.render`` → ``services.charts.render`` (the ``/api/visualize/render`` door);
* ``biblio.sources`` / ``biblio.build`` → ``services.biblio`` (the export guide and the
  bibliometrics node's own ``metrics.build``);
* ``paper.build`` → ``services.reports.paper.build_run`` (the ``/api/report/latex`` door).

A caller resolves a dataset or a run by id, never by path: the operation surface has no verb that
accepts an arbitrary path, so the project boundary stays structural.
"""

from __future__ import annotations

from capabilities_kernel.operations import Operation, OperationError, register

_READ = {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}
_WRITE = {'readOnlyHint': False, 'destructiveHint': False, 'idempotentHint': False, 'openWorldHint': False}


def _frame(dataset_id: str):
    from runtime import stores

    frame = stores.get_dataset_store().get(dataset_id)
    if frame is None:
        raise OperationError('dataset.unknown', f'no dataset {dataset_id!r}', status=404)
    return frame


def _register(frame, name: str) -> str:
    from runtime.stores import _register_dataset

    from services.datasets.store import SOURCE_ANALYSIS

    try:
        return _register_dataset(frame, name=name, source=SOURCE_ANALYSIS)
    except ValueError as exc:
        raise OperationError('dataset.tooBig', str(exc)) from exc


def _analysis_run(args: dict, _ctx: dict) -> dict:
    from services.analysis import direct
    from services.datasets.frames import json_safe_records

    dataset_id = str(args.get('dataset_id') or '').strip()
    frame = _frame(dataset_id)
    try:
        cleaned, report = direct.run_steps(frame, args.get('steps'))
    except direct.StepsNotObjectsError as exc:
        raise OperationError('analysis.stepsInvalid', str(exc)) from exc
    except direct.StepsNeedWorkflowError as exc:
        raise OperationError(
            'analysis.needsWorkflow',
            'these steps need a workflow run (a model, a Stop flag and an answer cache): ' + ', '.join(exc.ops),
        ) from exc
    except (ValueError, TypeError) as exc:
        raise OperationError('analysis.invalid', str(exc)) from exc
    name = str(args.get('name') or 'cleaned')
    result_id = _register(cleaned, name)
    return {
        'ok': True,
        'dataset_id': result_id,
        'source_dataset_id': dataset_id,
        'row_count': int(len(cleaned)),
        'report': report,
        'preview': json_safe_records(cleaned, 10),
    }


def _chart_render(args: dict, _ctx: dict) -> dict:
    from services.charts.render import render
    from services.charts.visualizer import ChartConfigError

    dataset_id = str(args.get('dataset_id') or '').strip()
    frame = _frame(dataset_id)
    try:
        payload = render(frame, args)
    except (ChartConfigError, ValueError, KeyError, TypeError) as exc:
        raise OperationError('chart.invalid', str(exc)) from exc
    return {'ok': True, 'dataset_id': dataset_id, **payload}


def _biblio_sources(_args: dict, _ctx: dict) -> dict:
    from services.biblio.formats import accepted_extensions
    from services.biblio.sources import all_sources

    return {'ok': True, 'sources': all_sources(), 'extensions': list(accepted_extensions())}


def _biblio_build(args: dict, _ctx: dict) -> dict:
    import pandas as pd
    from core.refs import as_bool
    from runtime import paths

    from services.biblio import metrics
    from services.biblio.schema import collect_problems

    dataset_id = str(args.get('dataset_id') or '').strip()
    frame = _frame(dataset_id)
    params = args.get('params') or {}
    if not isinstance(params, dict):
        raise OperationError('biblio.invalid', 'params must be an object')
    problems = collect_problems(params)
    if problems:
        first = problems[0]
        raise OperationError('biblio.invalid', f'{first.get("code")}: {first.get("context")}')
    label = str(args.get('title') or 'biblio')
    result = metrics.build(frame, params, label)
    summary = result.get('summary') or {}
    shape = str(summary.get('output_shape') or params.get('output_shape') or 'nodes')
    rows = {
        'edges': result.get('edges'),
        'clusters': result.get('clusters'),
        'bursts': result.get('bursts'),
        'variation': result.get('variation'),
        'dual_map': result.get('rows'),
    }.get(shape)

    table = pd.DataFrame(rows if rows is not None else result.get('rows') or [])
    result_id = _register(table, label)
    files = {}
    if as_bool(args.get('export')):
        try:
            files = metrics.export_result(result, paths.active().export_dir, label)
        except Exception as exc:  # the table is already stored; name the export failure
            raise OperationError('biblio.exportFailed', str(exc)) from exc
    return {
        'ok': True,
        'dataset_id': result_id,
        'source_dataset_id': dataset_id,
        'shape': shape,
        'rows': int(len(table)),
        'columns': [str(column) for column in table.columns],
        'summary': summary,
        'files': {str(kind): str(path) for kind, path in (files or {}).items()},
    }


def _report_render(args: dict, _ctx: dict) -> dict:
    from runtime import paths
    from runtime.stores import get_run_store

    from i18n import t
    from services.reports.html import ReportService
    from services.reports.ledger import export_dirs, nodes_for_run

    if args.get('include_conclusion'):
        raise OperationError(
            'report.conclusionUnavailable',
            'a model conclusion needs a provider key and stays in the panel; render the report without it',
        )
    options = args.get('options') or {}
    if not isinstance(options, dict):
        raise OperationError('report.invalid', 'options must be an object')
    run_id = str(args.get('run_id') or '').strip()
    store = get_run_store()
    nodes, meta = nodes_for_run(run_id, store)
    if nodes is None:
        raise OperationError('run.unknown', f'no run {run_id!r}', status=404)
    if not any(node['rows'] for node in nodes):
        raise OperationError('report.noData', f'run {run_id!r} stored no rows to report on')
    export_dir, manual_dir, group = export_dirs(run_id, store, paths.active().export_dir)
    report = ReportService(export_dir, image_dirs=[manual_dir] if manual_dir else [])
    workflow_name = meta.get('workflow_name') or 'workflow'
    title = str(args.get('title') or '').strip()
    name = title or workflow_name
    markup = report.build(
        title or t('report.default_title', name=workflow_name),
        nodes,
        meta,
        options=options,
    )
    try:
        saved = report.save(markup, name)
    except OSError as exc:
        raise OperationError('report.saveFailed', str(exc)) from exc
    if group:
        store.record_file(run_id, '', saved['name'], 'report_html', group=group)
    return {'ok': True, 'run_id': run_id, **saved, 'charts': markup.count('<figure>')}


def _paper_build(args: dict, _ctx: dict) -> dict:
    from runtime.stores import get_run_store

    from services.reports import paper

    run_id = str(args.get('run_id') or '').strip()
    if not get_run_store().get_run(run_id):
        raise OperationError('run.unknown', f'no run {run_id!r}', status=404)
    result = paper.build_run(run_id, title=str(args.get('title') or '').strip())
    if result.get('error'):
        raise OperationError('paper.failed', str(result['error']))
    return {
        'ok': True,
        'run_id': run_id,
        'pdf': result['pdf_file'],
        'tex': result['tex_file'],
        'figures': result['figures'],
        'tables': result['tables'],
    }


def _declared() -> tuple[Operation, ...]:
    return (
        Operation(
            id='analysis.run',
            title='Run analysis steps on a dataset',
            description=(
                'Apply a deterministic cleaning/analysis pipeline to a stored dataset and store the '
                'result as a new dataset. A model-backed step is refused by name: those need a workflow run.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'dataset_id': {'type': 'string', 'description': 'The table to clean.'},
                    'steps': {
                        'type': 'array',
                        'items': {'type': 'object'},
                        'description': 'Ordered steps, each {op, params}; see analysis.catalog for the ops.',
                    },
                    'name': {'type': 'string', 'description': 'Name for the result dataset.'},
                },
                'required': ['dataset_id', 'steps'],
            },
            handler=_analysis_run,
            output_schema={'type': 'object'},
            annotations=_WRITE,
            permissions=('write:project',),
            errors=('dataset.unknown', 'analysis.stepsInvalid', 'analysis.needsWorkflow', 'analysis.invalid'),
        ),
        Operation(
            id='chart.render',
            title='Render a chart from a dataset',
            description=(
                'Render one registered chart type from a stored dataset: the ECharts option (or a PNG) '
                'plus the optional LaTeX figure/table. Read chart.catalog for the chart keys and the '
                'columns each one requires; a missing column is refused by name.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'dataset_id': {'type': 'string'},
                    'chart_type': {'type': 'string', 'description': 'A key from chart.catalog.'},
                    'x_field': {'type': 'string'},
                    'y_field': {'type': 'string'},
                    'value_field': {'type': 'string'},
                    'title': {'type': 'string'},
                    'engine': {'type': 'string', 'enum': ['echarts', 'matplotlib']},
                    'emit_latex': {'type': 'boolean', 'default': True},
                    'emit_latex_table': {'type': 'boolean', 'default': True},
                },
                'required': ['dataset_id', 'chart_type'],
            },
            handler=_chart_render,
            output_schema={'type': 'object'},
            annotations=_WRITE,
            permissions=('write:project',),
            errors=('dataset.unknown', 'chart.invalid'),
        ),
        Operation(
            id='biblio.sources',
            title='List the readable bibliographic exports',
            description=(
                'One entry per database or citation manager the importer can read, with the file '
                'extensions it accepts. Use it before asking the user which export to download.'
            ),
            input_schema={'type': 'object', 'properties': {}},
            handler=_biblio_sources,
            output_schema={'type': 'object'},
            annotations=_READ,
            permissions=('read:project',),
        ),
        Operation(
            id='biblio.build',
            title='Build a bibliometric network',
            description=(
                'Turn a bibliographic record table into one row per entity (keywords, authors, documents, '
                'journals, …) with its metrics and JSON links, stored as a dataset. `output_shape` chooses '
                'the table; `export` also files the CSV/GraphML artifacts under exports/.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'dataset_id': {'type': 'string', 'description': 'The normalized record table.'},
                    'params': {
                        'type': 'object',
                        'description': 'The biblio node parameters (entity_type, output_shape, top_n, …).',
                    },
                    'title': {'type': 'string'},
                    'export': {'type': 'boolean', 'default': False},
                },
                'required': ['dataset_id'],
            },
            handler=_biblio_build,
            output_schema={'type': 'object'},
            annotations=_WRITE,
            permissions=('write:project',),
            errors=('dataset.unknown', 'biblio.invalid', 'biblio.exportFailed', 'dataset.tooBig'),
        ),
        Operation(
            id='report.render',
            title='Render the HTML report for a run',
            description=(
                'Build the self-contained HTML report for a finished run: its stored node tables, the '
                'figures it filed and the optional options the panel offers. The model-written conclusion '
                'is refused by name here — it needs a provider key and stays in the panel.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'run_id': {'type': 'string'},
                    'title': {'type': 'string'},
                    'options': {'type': 'object', 'description': 'The panel’s report options object.'},
                    'include_conclusion': {
                        'type': 'boolean',
                        'default': False,
                        'description': 'Refused by name when true: no model calls from this surface.',
                    },
                },
                'required': ['run_id'],
            },
            handler=_report_render,
            output_schema={'type': 'object'},
            annotations=_WRITE,
            permissions=('write:project',),
            errors=('run.unknown', 'report.noData', 'report.invalid', 'report.conclusionUnavailable'),
        ),
        Operation(
            id='paper.build',
            title='Build the paper for a run',
            description=(
                'Assemble and compile one LaTeX/PDF paper from a finished run: its filed figures, its '
                'three-line tables and a method section read from the saved canvas. Only what the run '
                'filed is included; a chart that filed nothing is named as missing.'
            ),
            input_schema={
                'type': 'object',
                'properties': {
                    'run_id': {'type': 'string'},
                    'title': {'type': 'string'},
                },
                'required': ['run_id'],
            },
            handler=_paper_build,
            output_schema={'type': 'object'},
            annotations=_WRITE,
            permissions=('write:project',),
            errors=('run.unknown', 'paper.failed'),
        ),
    )


def register_academic_operations() -> None:
    """Idempotent, like the other hand-written operation modules."""
    from capabilities_kernel import operations

    for operation in _declared():
        if operations.get(operation.id) is None:
            register(operation)
