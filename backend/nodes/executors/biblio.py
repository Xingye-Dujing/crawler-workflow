"""Bibliometric node: records in, one node/attribute row per entity out.

The result is a plain row table on purpose (not a chart spec): the run store persists it, a resume
reuses it, and a downstream Visualize node draws it. GraphML/CSV artifacts are a side effect of the
node, registered in the run→files ledger when a run context is present.
"""

import contextlib

import pandas as pd
from core.refs import as_bool
from runtime import paths
from runtime.state import add_log
from runtime.stores import _load_dataset

from i18n import t
from nodes.context import NodeCall, node_params
from services.biblio import metrics
from services.biblio.schema import CITATION_TYPES, COUPLING_TYPES
from services.biblio.schema import collect_problems as biblio_param_problems
from services.biblio.schema import output_columns as biblio_output_columns
from services.biblio.schema import read_columns as biblio_read_columns
from services.datasets.frames import json_safe_records as _json_safe_records


def validate_node(node: dict, context) -> list[dict]:
    """One table parent plus every parameter the network refuses before a run is paid for."""
    problems: list[dict] = []
    parents = context.parent_ids()
    if not context.has_data_input():
        problems.append({'code': 'engine.biblio_no_input', 'message_key': 'engine.biblio_no_input'})
    elif len(parents) > 1:
        problems.append(
            {
                'code': 'engine.biblio_multi_input',
                'message_key': 'engine.biblio_multi_input',
                'context': {'n': len(parents)},
            },
        )
    problems += biblio_param_problems(node.get('params') or {})
    return problems


def emit_columns(
    node: dict,
    merged: list[str] | None,
    _parents: list[list[str] | None] | None = None,
) -> list[str]:
    """The record table a biblio node writes, from the fixed columns of its entity type."""
    return biblio_output_columns(node_params(node), merged or [])


def read_columns(node: dict) -> list[str]:
    """Which columns this node reads from its input, per entity and label source.

    An explicit label source is a hard read; ``all`` is the lenient historical mix and asks
    nothing (a table without 摘要 still labels from its keywords).
    """
    params = node_params(node)
    entity = str(params.get('entity_type') or 'keyword')
    columns = biblio_read_columns(params)
    found: list[str] = []
    if entity in CITATION_TYPES or entity in COUPLING_TYPES:
        found += [columns['reference'], columns['year']]
        if entity in ('document', 'bibliographic_coupling'):
            found.append(columns['title'])
        if entity == 'journal':
            found.append(columns['entity'])
    elif entity == 'term':
        found.append(columns['year'])
    else:
        found += [columns['entity'], columns['year']]
    if str(params.get('min_tc') or '').strip():
        found.append(columns['tc'])
    if str(params.get('min_usage') or '').strip():
        found.append(columns['usage'])
    for key in ('sentiment_column', 'topic_column'):
        value = str(params.get(key) or '').strip()
        if value:
            found.append(value)
    source = str(params.get('label_source') or 'all')
    if source == 'title':
        found.append(columns['title'])
    elif source == 'abstract':
        found.append(columns['abstract'])
    elif source == 'keywords':
        found.append(columns['entity'] if entity == 'keyword' else '关键词')
    elif source == 'author':
        found.append(columns['entity'] if entity == 'author' else '作者')
    if str(params.get('output_shape') or '') == 'dual_map':
        found += ['参考文献', '来源期刊', '学科', '年份']
    return found


def execute_biblio_node(node: dict, current_input: list, upstream: list = None, ctx: dict = None):
    params = node.get('params') or {}
    label = str(node.get('title') or node.get('id') or 'biblio')
    if not current_input:
        raise ValueError(t('engine.biblio_no_input', nid=label))
    if upstream is not None and len(upstream) > 1:
        raise ValueError(t('engine.biblio_multi_input', nid=label, n=len(upstream)))

    basemap_df = None
    basemap_id = str(params.get('basemap_dataset_id') or '').strip()
    if basemap_id:
        basemap_df = _load_dataset(basemap_id)
        if basemap_df is None:
            raise ValueError(t('biblio.dual_map_needs_basemap', nid=label))
    result = metrics.build(pd.DataFrame(current_input), params, label, basemap_df=basemap_df)
    summary = result.get('summary') or {}
    entity = str(summary.get('entity_type') or params.get('entity_type') or 'keyword')
    window = summary.get('window') or {}
    for note in result.get('notes') or []:
        add_log(note)

    shape = str(summary.get('output_shape') or params.get('output_shape') or 'nodes')
    rows = {
        'edges': result['edges'],
        'clusters': result['clusters'],
        'bursts': result['bursts'],
        'variation': result['variation'],
        'dual_map': result['rows'],
    }.get(shape, result['rows'])

    # Cross-run monitoring runs BEFORE the export so the JSON artifact carries what was filed. Its
    # failures are NOT swallowed: a monitor that ate its own error would report a clean run while
    # watching nothing at all.
    watch = _watch_capture(node, ctx, params, rows, shape, entity)
    if watch:
        for note in watch['notes']:
            add_log(note)
        summary['watch'] = {
            'project': watch['project']['name'],
            'snapshot': watch['snapshot'],
            'baseline': watch['baseline'],
            'totals': _watch_totals(watch['diff']),
        }
        if ctx and ctx.get('store') and ctx.get('run_id'):
            with contextlib.suppress(Exception):
                ctx['store'].record_file(ctx['run_id'], str(node.get('id') or ''), watch['file'], 'biblio_watch')

    if as_bool(params.get('export_files'), True):
        try:
            run_id = str((ctx or {}).get('run_id') or '')
            stem = f'{label}-{node.get("id") or "biblio"}'
            if run_id:
                # A run's artifacts belong to THAT run. Named by title alone, run B rewrote run
                # A's tables while both ledgers kept pointing at one path — the same defect the
                # visualize executor fixed by putting the run id FIRST (sanitize keeps the head).
                stem = f'{run_id}-{node.get("id") or "biblio"}-{label}'
            files = metrics.export_result(result, str((ctx or {}).get('export_dir') or paths.active().export_dir), stem)
        except Exception as exc:
            raise ValueError(t('biblio.export_failed', err=exc)) from exc
        if ctx and ctx.get('store') and ctx.get('run_id'):
            for kind, path in files.items():
                with contextlib.suppress(Exception):
                    ctx['store'].record_file(ctx['run_id'], str(node.get('id') or ''), path, kind)

    add_log(
        t(
            'biblio.build_done',
            entity=t(f'biblio.entity.{entity}'),
            nodes=summary.get('nodes', len(result.get('rows') or [])),
            edges=summary.get('edges', len(result.get('edges') or [])),
            start=window.get('start', ''),
            end=window.get('end', ''),
        )
    )
    return _json_safe_records(pd.DataFrame(rows))


def _watch_capture(node: dict, ctx: dict | None, params: dict, rows: list, shape: str, entity: str) -> dict | None:
    """File this run's network into a project and diff it against the capture before it.

    ``None`` when the node watches nothing, which is every canvas written before the parameter
    existed. The run record is read for the workflow's name and start moment because a capture
    labelled with an opaque id cannot be read back as a timeline in the panel.
    """
    if not str(params.get('watch_project') or '').strip():
        return None
    from runtime.stores import get_biblio_store

    from services.biblio import monitor

    store = (ctx or {}).get('store')
    run_id = str((ctx or {}).get('run_id') or '')
    run_record = store.get_run(run_id) if store and run_id else None
    return monitor.watch(
        rows,
        params,
        node_id=str(node.get('id') or 'biblio'),
        run_id=run_id,
        workflow_name=str((run_record or {}).get('workflow_name') or ''),
        dataset_id=monitor.upstream_dataset_id(
            str((run_record or {}).get('workflow_name') or ''), str(node.get('id') or '')
        ),
        entity_type=entity,
        shape=shape,
        biblio=get_biblio_store(),
        export_dir=str((ctx or {}).get('export_dir') or paths.active().export_dir),
        stamp=str((run_record or {}).get('started_at') or ''),
    )


def _watch_totals(diff: dict | None) -> dict:
    """The uncapped counts of the comparison, so the artifact says how much there was even though
    the diff caps what it names."""
    if not diff:
        return {}
    return {
        f'{group}.{key}': int((diff[group][key] or {}).get('total') or 0)
        for group, keys in (
            ('nodes', ('added', 'removed', 'changed')),
            ('edges', ('added', 'removed', 'weight_changed')),
            ('clusters', ('added', 'removed', 'relabeled', 'size_changed')),
            ('bursts', ('added', 'removed', 'strength_changed')),
        )
        for key in keys
    }


def run(node: dict, call: NodeCall) -> list:
    return execute_biblio_node(node, call.current_input, upstream=call.upstream, ctx=call.ctx)
