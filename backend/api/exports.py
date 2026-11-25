"""导出文件 Blueprint — the ``/api/export/*`` cluster, split out of ``app.py``.

The export folder's writer and browser: ``/api/export/save`` writes a table out in any
format, and ``/api/exports/{list,download,delete,clear}`` read and manage what is there.
Every helper it needs is already reachable without importing ``app`` — the file operations
live in ``services.exports.browser`` (imported lazily, as before), the request coercions in
``api.http``, the dataframe resolution in ``api.resolution``, the lock ledger in
``services.lock_store``, the format writers in ``services.exports.writer`` and the run-in-flight
check in ``state.any_run_live``. Paths and behaviour are unchanged.
"""

import logging
import os

from core.refs import sanitize_filename
from core.values import safe_int as _safe_int
from flask import Blueprint, jsonify, request
from runtime import paths
from runtime.state import any_run_live
from runtime.stores import get_run_store

from api.http import _bad_body, _bad_param, _json_body
from api.resolution import _resolve_payload_dataframe
from i18n import t
from services import lock_store
from services.exports.writer import DataExporter, UnsupportedFormatError

logger = logging.getLogger(__name__)

bp = Blueprint('exports', __name__)


def _delete_export_rows(rows) -> dict:
    """Delete ledger rows that carry ``{group, name}`` through the group resolver."""
    from services.exports.browser import delete_export_file
    from services.exports.groups import resolve_member

    store = get_run_store()
    counts = {'removed': 0, 'skipped_locked': 0, 'missing': 0}
    for row in rows:
        name = os.path.basename(str(row.get('name') or ''))
        group = str(row.get('group') or '')
        if not name:
            continue
        if lock_store.is_locked('exports', name):
            counts['skipped_locked'] += 1
            continue
        path = resolve_member(paths.active().export_dir, group, name) if group else ''
        if not path:
            from services.exports.browser import resolve_export_file

            path = resolve_export_file(paths.active().export_dir, name)
        if path and delete_export_file(os.path.dirname(path), name):
            counts['removed'] += 1
        else:
            counts['missing'] += 1
        store.forget_file(name)
    return counts


def _delete_export_names(names) -> dict:
    """Delete a set of export files by name, one at a time, and keep the run ledger honest.

    Locked (“固定”) files are SKIPPED, never removed — the same rule ``/clear`` and ``/delete``
    already honour, so a pinned artefact outlives every bulk clear. A name already gone from disk
    counts as ``missing`` but still drops its ledger row, because the whole point of the ledger is
    to describe files that exist; a row pointing at nothing would make 智能清除 promise to delete
    what is already gone. Deletion always goes through the export browser's resolver (refuses
    traversal / outside-``EXPORT_DIR``), so a ledger row can never become a path oracle.
    """
    from services.exports.browser import delete_export_file

    store = get_run_store()
    counts = {'removed': 0, 'skipped_locked': 0, 'missing': 0}
    for name in names:
        clean = os.path.basename(str(name or ''))
        if not clean:
            continue
        if lock_store.is_locked('exports', clean):
            counts['skipped_locked'] += 1
            continue
        if delete_export_file(paths.active().export_dir, clean):
            counts['removed'] += 1
        else:
            counts['missing'] += 1
        store.forget_file(clean)
    return counts


@bp.route('/api/export/save', methods=['POST'])
def export_dataset():
    """Save any dataset (uploaded, pasted, cleaned, or a workflow result)
    to disk in the requested format — independent of a workflow's Save node."""
    data = _json_body()
    if data is None:
        return _bad_body()
    df, error = _resolve_payload_dataframe(data)
    if error is not None:
        return error

    # The exporter calls ``fmt.lower()`` and ``os.path.splitext(filename)`` on
    # what it is handed, so a number in either field raised AttributeError — a
    # 500 for a value the caller could simply have left out. The name is cleaned
    # *before* the format is inferred from its extension, so both calls below see
    # a real string.
    raw_format = data.get('format')
    if raw_format is not None and not isinstance(raw_format, str):
        return _bad_param('format')
    filename = sanitize_filename(data.get('filename', 'export.csv'))
    fmt = raw_format.strip() if isinstance(raw_format, str) else ''
    fmt = fmt or DataExporter.infer_format(filename)
    filename = DataExporter.normalize_filename(filename, fmt)
    filepath = os.path.join(paths.active().export_dir, filename)
    try:
        text_column = data.get('text_column')
        result = DataExporter.save(
            df, filepath, fmt=fmt, text_column=text_column if isinstance(text_column, str) else None
        )
    except UnsupportedFormatError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except (TypeError, ValueError) as e:
        # A writer that cannot handle the frame's contents (an unhashable cell in
        # a json export) is still a request the caller can fix.
        return jsonify({'ok': False, 'error': str(e)}), 400
    except OSError:
        # The message is the file system talking: a full disk, a path another process holds, a
        # permission the account lacks — internal detail, and on some platforms it quotes the whole
        # absolute path. The traceback belongs in the log; the caller gets a sentence they can act on.
        logger.exception(t('misc.export_failed'))
        return jsonify({'ok': False, 'error': t('api.exportFailedWrite')}), 500
    return jsonify({'ok': True, **result})


@bp.route('/api/exports/list', methods=['GET'])
def exports_list():
    """Every export file, newest first, with the totals for the panel header."""
    from services.exports.browser import export_usage, list_exports

    limit = _safe_int(request.args.get('limit'), 200, minimum=1, maximum=500)
    rows = list_exports(paths.active().export_dir, limit=limit)
    usage = export_usage(paths.active().export_dir)
    # The absolute path stays on the server: the panel never rendered it, and handing every
    # signed-in account the account tree's location is reconnaissance for a path attack.
    return jsonify({'ok': True, 'exports': rows, **usage})


@bp.route('/api/exports/tree', methods=['GET'])
def exports_tree():
    """Groups and their files. The run ledger owns the grouping; the panel renders it as a tree."""
    from services.exports.groups import build_tree

    ledger = get_run_store().run_ledger()
    groups = build_tree(paths.active().export_dir, ledger, limit=_safe_int(request.args.get('limit'), 200, 1, 500))
    return jsonify(
        {
            'ok': True,
            'groups': groups,
            'files': sum(len(group['files']) for group in groups),
            'bytes': sum(sum(int(row.get('size') or 0) for row in group['files']) for group in groups),
        }
    )


def _group_for_name(name: str) -> str:
    row = get_run_store().find_file(name)
    return str((row or {}).get('group') or '')


@bp.route('/api/exports/download', methods=['GET'])
def exports_download():
    """Send one export file by name — never by path.

    An unresolvable name answers 404 the same way whether it was traversal or
    simply absent, because distinguishing them would turn this route into an
    oracle for what exists outside the export directory.
    """
    from flask import send_file

    from services.exports.browser import is_downloadable
    from services.exports.groups import resolve_member

    name = request.args.get('name', '')
    group = request.args.get('group', '') or _group_for_name(name)
    path = resolve_member(paths.active().export_dir, group, name) if group else ''
    if not path:
        from services.exports.browser import resolve_download_path

        path = resolve_download_path(paths.active().export_dir, name)
    if not path or not is_downloadable(path):
        return jsonify({'ok': False, 'error': t('api.exportNotFound', name=name)}), 404
    return send_file(path, as_attachment=True, download_name=os.path.basename(path))


@bp.route('/api/exports/download-batch', methods=['POST'])
def exports_download_batch():
    """Send one ZIP for a multi-selection. Every member goes through the single-file resolver.

    The browser never sends a path and never decides what is safe to download: ``{group, name}``
    pairs are resolved by the group ledger, checked by the same ``is_downloadable`` answer the
    single-file route uses, and any bad pair refuses the whole request BY NAME. A partially
    built archive that silently omits a file would look exactly like a successful batch.
    """
    import io
    import zipfile

    from flask import send_file

    from services.exports.browser import is_downloadable
    from services.exports.groups import resolve_member

    data = _json_body()
    if data is None:
        return _bad_body()
    items = data.get('items')
    if not isinstance(items, list) or not items:
        return _bad_param('items')
    root = paths.active().export_dir
    buffer = io.BytesIO()
    names = set()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        for item in items:
            if not isinstance(item, dict):
                return _bad_param('items')
            name = os.path.basename(str(item.get('name') or ''))
            group = str(item.get('group') or '') or _group_for_name(name)
            path = resolve_member(root, group, name) if group else ''
            if not path:
                from services.exports.browser import resolve_download_path

                path = resolve_download_path(root, name)
            if not path or not is_downloadable(path):
                return jsonify({'ok': False, 'error': t('api.exportNotFound', name=name)}), 404
            # ZIP entry names use '/' on every platform; os.path.join would write a literal
            # backslash on Windows and make the same request produce a different archive.
            arcname = f'{group}/{name}' if group else name
            if arcname in names:
                return jsonify({'ok': False, 'error': t('api.exportBatchDuplicate', name=arcname)}), 400
            names.add(arcname)
            archive.write(path, arcname)
    buffer.seek(0)
    return send_file(buffer, mimetype='application/zip', as_attachment=True, download_name='exports.zip')


@bp.route('/api/exports/delete', methods=['POST'])
def exports_delete():
    """Delete exactly one export file. No prefixes, no recursion."""
    from services.exports.browser import delete_export_file
    from services.exports.groups import resolve_member

    data = _json_body()
    if data is None:
        return _bad_body()
    name = data.get('name')
    if not isinstance(name, str) or not name.strip():
        return _bad_param('name')
    clean = sanitize_filename(name, truncate=False)
    group = str(data.get('group') or '') or _group_for_name(clean)
    if not clean:
        return jsonify({'ok': False, 'error': t('api.exportNotFound', name=name)}), 404
    if lock_store.is_locked('exports', clean):
        return jsonify({'ok': False, 'error': t('lock.refuse')}), 409
    path = resolve_member(paths.active().export_dir, group, clean) if group else ''
    if not path:
        from services.exports.browser import resolve_export_file

        path = resolve_export_file(paths.active().export_dir, clean)
    gone = bool(path and delete_export_file(os.path.dirname(path), os.path.basename(path)))
    if gone:
        lock_store.drop('exports', clean)
        get_run_store().forget_file(clean)
    payload = {'ok': gone, 'deleted': gone, 'name': os.path.basename(clean)}
    if group:
        payload['group'] = group
    return jsonify(payload)


@bp.route('/api/exports/clear', methods=['POST'])
def exports_clear():
    """Empty the export folder — the panel's 清空 button.

    One name at a time through :func:`delete_export_file`, over exactly the listing the panel
    shows. That is deliberate: the rules which stop a workflow-authored name from reaching
    outside ``data/exports`` (no sub-directories, no symlink pointing elsewhere, no prefix
    match) are then a single implementation that cannot drift from a second bulk one.

    Refused outright while a run is live — a streaming node is writing part files into this
    very directory, and the panel cannot tell a finished artefact from one still being appended.
    """
    from services.exports.browser import export_usage

    data = _json_body()
    if data is None:
        return _bad_body()
    if data.get('confirm') is not True:
        return jsonify({'ok': False, 'error': t('api.needConfirm')}), 400
    if any_run_live():
        return jsonify({'ok': False, 'error': t('exports.clearBusy')}), 409
    from services.exports.browser import list_exports
    from services.exports.groups import build_tree

    removed = 0
    offset = 0
    while True:
        before = removed
        batch = list_exports(paths.active().export_dir, offset=offset)
        if not batch:
            break
        removed += _delete_export_rows([{'group': '', 'name': row['name']} for row in batch])['removed']
        offset = offset + len(batch) if removed == before else 0
    for group in build_tree(paths.active().export_dir, get_run_store().run_ledger(), limit=500):
        removed += _delete_export_rows([{'group': group['id'], 'name': file['name']} for file in group['files']])[
            'removed'
        ]
    # Count the DIRECTORY, not a capped listing: quoting MAX_ENTRIES as "left" was the same
    # error ``export_usage`` was written to stop.
    left = int(export_usage(paths.active().export_dir)['files'])
    logger.warning(t('exports.cleared', n=removed))
    return jsonify({'ok': True, 'removed': removed, 'left': left})


@bp.route('/api/exports/ledger', methods=['GET'])
def exports_ledger():
    """Every run that wrote export files, with its record header and its file list.

    Backs the 智能清除 selectors. Reads the run→files ledger, never the directory scan: only a run
    the ledger knows about can be cleared by record, so the panel offers exactly the actionable set.
    """
    return jsonify({'ok': True, 'ledger': get_run_store().run_ledger()})


def _smart_clear_guards(data):
    """Shared precondition for the two smart-clear routes: a response tuple to return, or None.

    A bulk clear of a run's files while ANY run is live is refused with 409 for the same reason
    ``/clear`` is: a streaming node is writing part files into this very directory and the ledger
    cannot tell the file just flushed from one still being appended. Requiring ``confirm`` keeps the
    door identical to every other destructive bulk action here (400 without it).
    """
    if data is None:
        return _bad_body()
    if data.get('confirm') is not True:
        return jsonify({'ok': False, 'error': t('api.needConfirm')}), 400
    if any_run_live():
        return jsonify({'ok': False, 'error': t('exports.clearBusy')}), 409
    return None


@bp.route('/api/exports/clear-run', methods=['POST'])
def exports_clear_run():
    """Remove every file one run wrote, by that run's ledger — 智能清除“按运行”.

    Deletes exactly the recorded names (through the browser's resolver, skipping 固定 files); the
    run record and its checkpointed ROWS are untouched — this clears disk artefacts, not history.
    """
    data = _json_body()
    refusal = _smart_clear_guards(data)
    if refusal is not None:
        return refusal
    run_id = data.get('run_id')
    if not isinstance(run_id, str) or not run_id.strip():
        return _bad_param('run_id')
    store = get_run_store()
    files = store.files_for_run(run_id.strip())
    result = _delete_export_rows(files)
    result['ok'] = True
    result['run_id'] = run_id.strip()
    result['requested'] = len(files)
    return jsonify(result)


@bp.route('/api/exports/clear-run-parts', methods=['POST'])
def exports_clear_run_parts():
    """Remove only one source node's shards from one run, keeping the merged file — 智能清除“按节点”.

    Scoped to ``(run_id, node_id, kind='part')`` so it can never touch a different run, a different
    node, or the merged/live result the run still needs. This is the routine cleanup after a
    batched crawl: the parts did their job feeding the merge, and now they are just clutter.
    """
    data = _json_body()
    refusal = _smart_clear_guards(data)
    if refusal is not None:
        return refusal
    run_id = data.get('run_id')
    node_id = data.get('node_id')
    if not isinstance(run_id, str) or not run_id.strip():
        return _bad_param('run_id')
    if not isinstance(node_id, str) or not node_id.strip():
        return _bad_param('node_id')
    store = get_run_store()
    files = store.files_for_run(run_id.strip(), node_id=node_id.strip(), kind='part')
    result = _delete_export_rows(files)
    result['ok'] = True
    result['run_id'] = run_id.strip()
    result['node_id'] = node_id.strip()
    result['requested'] = len(files)
    return jsonify(result)


@bp.route('/api/exports/clear-name', methods=['POST'])
def exports_clear_name():
    """Remove one BATCH of shard files by name — 依据名字“清除该批分片”.

    The panel clicks one part file; this deletes every ``{stem}.part{NNN}{ext}`` sharing its stem
    and extension, and ONLY those: the merged ``{stem}{ext}``, other stems, other extensions and
    “固定”(pinned) files are kept. It is name-scoped (no run/node ledger needed) so it works from
    the flat listing, but every deletion still goes through the export browser's per-name resolver
    (no second bulk path that could drift), and it is refused while any run is live and without an
    explicit confirm — the same guards as the other bulk clears. A name that is not a shard is
    refused by name, never answered as a silent no-op."""
    from services.exports.browser import part_batch_names

    data = _json_body()
    refusal = _smart_clear_guards(data)
    if refusal is not None:
        return refusal
    name = data.get('name')
    if not isinstance(name, str) or not name.strip():
        return _bad_param('name')
    group = str(data.get('group') or '')
    from services.exports.groups import resolve_group_dir

    directory = (
        resolve_group_dir(paths.active().export_dir, group, must_exist=True) if group else paths.active().export_dir
    )
    if group and not directory:
        return jsonify({'ok': False, 'error': t('api.exportNotFound', name=name)}), 404
    batch = part_batch_names(directory, name)
    if batch is None:
        return jsonify({'ok': False, 'error': t('exports.notAPart', name=os.path.basename(name.strip()))}), 400
    result = _delete_export_rows([{'group': group, 'name': item} for item in batch])
    result['ok'] = True
    result['name'] = os.path.basename(name.strip())
    result['requested'] = len(batch)
    return jsonify(result)
