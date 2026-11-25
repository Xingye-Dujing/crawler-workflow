"""Chart Studio Blueprint — the ``/api/studio/*`` cluster, split out of ``app.py``.

The studio runs in a same-origin iframe and authors charts from a workflow dataset. These
endpoints close the loop: hand it real rows, and take the finished chart back as a file next
to the other workflow exports. The whole cluster and its private helpers/constants move
together — none is referenced by any other route — and every dependency is reachable without
importing ``app`` (``state``/``stores``/``api.resolution``/``api.http``/``core.refs``).
Paths and behaviour are unchanged; no monkeypatch seam on these handlers.
"""

import base64
import contextlib
import logging
import os
import re
import uuid

import pandas as pd
from core.atomic import replace as atomic_replace
from core.refs import sanitize_filename
from core.values import safe_int as _safe_int
from flask import Blueprint, jsonify
from runtime import paths
from runtime.state import _results_snapshot, execution_state, run_is_foreign
from runtime.stores import _load_dataset, get_run_store

from api.http import _bad_body, _bad_param, _json_body
from api.resolution import _durable_node_rows, _resolve_dataframe
from i18n import get_lang, t
from services.charts import pdf
from services.datasets.frames import json_safe_records as _json_safe_records
from services.reports import jobs


def _write_chart_artifact(filepath: str, write) -> None:
    """Stage a chart file beside its target and publish it with one replace.

    The export panel lists whatever sits in this directory and 报告 reads it straight back, so
    a crash, a full disk or a kill mid-write must not leave a half-written chart under a real
    name. The staged name keeps ``.part`` in it, which the export browser hides.
    """
    staged = f'{filepath}.{uuid.uuid4().hex[:8]}.part'
    try:
        write(staged)
        atomic_replace(staged, filepath)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(staged)
        raise


def _read_text(path: str) -> str:
    """A LaTeX source this program wrote, read back for compilation. Undecodable bytes become
    replacement characters rather than an exception: the file is the ledger's, so a refusal to
    read it would leave a button that fails with nothing to show."""
    with open(path, encoding='utf-8', errors='replace') as handle:
        return handle.read()


logger = logging.getLogger(__name__)

bp = Blueprint('studio', __name__)

STUDIO_MAX_ROWS = 5000
# A chart PNG is a few hundred KB; 20 MB is a generous ceiling that still keeps
# a malformed payload from ballooning the process.
MAX_IMAGE_BYTES = 20 * 1024 * 1024

# Why a candidate cannot be served. Stable short codes so the browser can
# localise them; the picker shows a short form inline and the long form as a
# tooltip / toast.
SRC_NO_UPSTREAM = 'no_upstream'
SRC_NO_RESULT = 'no_result'
SRC_STALE_DATASET = 'stale_dataset'
SRC_EMPTY = 'empty'
SRC_ERROR = 'error'
STUDIO_MAX_CANDIDATES = 500
# Column names travel with each probe so the picker can tell the user what is
# inside a node before they combine it; only the first few are ever shown.
PROBE_MAX_COLUMNS = 24
# How many nodes one merged load may combine.
STUDIO_MAX_SOURCES = 50


def _first_tabular_result():
    """Return (node_id, DataFrame) for the first node that produced a tabular
    result, or (None, None). Used as a fallback so the Chart Studio still gets
    data when the user picked a node that has not produced output yet."""
    if run_is_foreign():
        # The live results dict is process-wide; a foreign run's rows are not this caller's.
        return None, None
    for node_id, result in _results_snapshot().items():
        if isinstance(result, list) and result:
            return node_id, pd.DataFrame(result)
    return None, None


def _merge_unique_names(names: list, used: dict) -> list:
    """Make a frame's column names unique across everything already merged.

    A repeat gets the source's ordinal appended (`freq` → `freq_2`), and that
    again (`freq_2_3`) if even that is taken — the studio binds columns by name,
    so two columns called `freq` would make the second one unreachable.
    """
    out = []
    for raw in names:
        name = str(raw)
        if name not in used:
            used[name] = 1
            out.append(name)
            continue
        # `used[name]` doubles as the ordinal to try next for that name.
        used[name] += 1
        candidate = f'{name}_{used[name]}'
        while candidate in used:
            used[name] += 1
            candidate = f'{name}_{used[name]}'
        used[candidate] = 1
        out.append(candidate)
    return out


def _merge_frames(frames: list, mode: str) -> tuple[pd.DataFrame, str]:
    """Combine several nodes' tables into one. → (DataFrame, mode actually used)

    Both modes place whole tables next to each other, the way you would paste
    them into one sheet — never interleaved. Nothing is matched up by value, so
    the result is always a full rectangle with no half-empty rows:

    rows — put the other table *below*: its rows are appended after the first
           table's, re-using the first table's column names for the columns they
           line up with. Nothing is dropped and nothing is left blank.
    side — put the other table *to the right*: its columns are appended after
           the first table's, row 1 next to row 1. A shorter table just stops
           early.
    """
    if len(frames) < 2:
        return frames[0], 'rows'
    if mode in ('side', 'columns', 'right'):
        parts = []
        used: dict = {}
        for frame in frames:
            part = frame.reset_index(drop=True).copy()
            part.columns = _merge_unique_names(list(part.columns), used)
            parts.append(part)
        return pd.concat(parts, axis=1), 'side'

    # Appending rows. Identical column sets stack by name (the ordinary case:
    # two word-frequency tables joined end to end).
    base = [str(c) for c in frames[0].columns]
    if all([str(c) for c in f.columns] == base for f in frames[1:]):
        return pd.concat(frames, ignore_index=True, sort=False), 'rows'

    # Different schemas: line the tables up by *position* instead, so the second
    # table lands under the first rather than on the empty cells beside it.
    width = max(len(f.columns) for f in frames)
    header = list(base)
    for frame in frames[1:]:
        for idx, col in enumerate(frame.columns):
            if idx >= len(header):
                header.append(str(col))
    header = header[:width]

    rows = []
    for frame in frames:
        for record in frame.itertuples(index=False, name=None):
            row = list(record)
            rows.append(row + [None] * (width - len(row)) if len(row) < width else row)
    return pd.DataFrame(rows, columns=header), 'rows'


def _column_names(df) -> list:
    """Column names for the picker's tooltip. Capped: the picker shows a handful
    and the probe runs for every node on the canvas."""
    try:
        return [str(c) for c in list(df.columns)[:PROBE_MAX_COLUMNS]]
    except Exception:
        return []


def _probe_source(payload: dict | None) -> tuple[bool, int, str, list]:
    """Can this payload produce a table right now? → (available, rows, reason,
    columns).

    Deliberately cheap. The picker probes every node on the canvas in one go, so
    for the two common cases — an uploaded dataset and a node's stored run
    result — the row count and column names are read straight off the stored
    DataFrame / list instead of materialising a copy. Only payloads carrying
    inline records have to go through _resolve_dataframe, because those are
    computed rather than stored.
    """
    if not isinstance(payload, dict):
        return False, 0, SRC_NO_UPSTREAM, []

    dataset_id = payload.get('dataset_id')
    if dataset_id:
        df = _load_dataset(dataset_id)
        if df is None:
            return False, 0, SRC_STALE_DATASET, []
        rows = len(df)
        return (True, rows, '', _column_names(df)) if rows else (False, 0, SRC_EMPTY, [])

    node_id = payload.get('node_id')
    if not node_id:
        return False, 0, SRC_NO_UPSTREAM, []
    run_id = str(payload.get('run_id') or '').strip()
    if not run_id and not run_is_foreign():
        result = execution_state['results'].get(node_id)
        if isinstance(result, list):
            rows = len(result)
            if not rows:
                return False, 0, SRC_EMPTY, []
            first = result[0]
            cols = list(first.keys()) if isinstance(first, dict) else []
            return True, rows, '', [str(c) for c in cols[:PROBE_MAX_COLUMNS]]

    # Nothing live (or a pinned run): fall back to the rows the node stored, so a
    # probe right after a page refresh answers instead of reporting "no data".
    stored = _durable_node_rows(node_id, payload.get('workflow_name') or '', run_id)
    if stored:
        cols = list(stored[0].keys()) if isinstance(stored[0], dict) else []
        return True, len(stored), '', [str(c) for c in cols[:PROBE_MAX_COLUMNS]]

    try:
        df = _resolve_dataframe(payload)
    except KeyError:
        return False, 0, SRC_NO_RESULT, []
    except Exception:
        logger.exception(t('misc.source_probe_failed'))
        return False, 0, SRC_ERROR, []
    rows = 0 if df is None else len(df)
    return (True, rows, '', _column_names(df)) if rows else (False, 0, SRC_EMPTY, [])


def _studio_dataset_merged(data: dict, sources: list):
    """Load several nodes at once and hand the studio a single merged table.

    A source that cannot be served is *skipped*, not fatal: the picker already
    greys those out, so this only happens when the probe went stale (a server
    restart wipes the in-memory results). Every source's fate is reported back so
    the bar can say "2 of 3 loaded" rather than quietly pretending.
    """
    limit = _safe_int(data.get('limit'), STUDIO_MAX_ROWS, minimum=1, maximum=STUDIO_MAX_ROWS)
    mode = str(data.get('merge') or 'concat').lower()
    frames = []
    report = []
    for src in sources[:STUDIO_MAX_SOURCES]:
        src = src if isinstance(src, dict) else {}
        node_id = str(src.get('node_id') or '')
        try:
            df = _resolve_dataframe(src)
            if df is None or df.empty:
                report.append({'node_id': node_id, 'ok': False, 'rows': 0, 'reason': SRC_EMPTY})
                continue
            frames.append(df)
            report.append(
                {
                    'node_id': node_id,
                    'ok': True,
                    'rows': len(df),
                    'columns': len(df.columns),
                    'reason': '',
                }
            )
        except KeyError:
            report.append({'node_id': node_id, 'ok': False, 'rows': 0, 'reason': SRC_NO_RESULT})
        except Exception:
            logger.exception(t('misc.studio_source_failed'))
            report.append({'node_id': node_id, 'ok': False, 'rows': 0, 'reason': SRC_ERROR})

    if not frames:
        return jsonify(
            {
                'ok': False,
                'code': 'no_result',
                'error': t('api.noSourceTable'),
                'sources': report,
            }
        )

    merged, used_mode = _merge_frames(frames, mode)
    total = len(merged)
    page = merged.iloc[:limit]
    return jsonify(
        {
            'ok': True,
            'columns': [str(c) for c in merged.columns],
            'rows': _json_safe_records(page),
            'total_rows': total,
            'truncated': total > limit,
            'merged': len(frames) > 1,
            'merge_mode': used_mode,
            'sources': report,
            'fallback': None,
        }
    )


@bp.route('/api/studio/dataset', methods=['POST'])
def studio_dataset():
    """Full tabular dump of a node's result / uploaded dataset.

    /api/data/preview is deliberately paginated for on-screen browsing; the
    studio needs the whole table in one shot so it can bind columns and series
    itself, so this returns everything up to STUDIO_MAX_ROWS.

    Two request shapes:

      {"node_id": …}                       one node — what the picker sends when
                                           exactly one row is selected
      {"sources": [{…}, {…}], "merge": …}  several nodes, merged into one table

    Node results only exist after a workflow run, and they live in memory, so a
    freshly (re)started server has none. For a single node we fall back to
    whichever node does have data and say so via `fallback`; a merged load never
    does that silently — it reports each source instead.
    """
    data = _json_body()
    if data is None:
        return _bad_body()
    sources = data.get('sources')
    if isinstance(sources, list) and sources:
        if len(sources) > 1:
            return _studio_dataset_merged(data, sources)
        src = sources[0] if isinstance(sources[0], dict) else {}
        limit = data.get('limit', STUDIO_MAX_ROWS)
        data = dict(src)
        data.setdefault('limit', limit)

    fallback_note = None
    try:
        df = _resolve_dataframe(data)
    except (KeyError, TypeError, ValueError) as e:
        # KeyError is a reference to a node whose result is gone — the case the
        # fallback below exists for. TypeError/ValueError are a payload of the
        # wrong *shape* (``{"data": 42}``), which used to escape the pandas
        # constructor as an HTML 500 the browser could not parse; both answer
        # with the same ok:false + code the picker already localises.
        fb_id, fb_df = _first_tabular_result()
        if fb_df is None or fb_df.empty:
            return jsonify({'ok': False, 'code': 'no_result', 'error': str(e)})
        df = fb_df
        fallback_note = {'requested': data.get('node_id'), 'used': fb_id}

    limit = _safe_int(data.get('limit'), STUDIO_MAX_ROWS, minimum=1, maximum=STUDIO_MAX_ROWS)
    total = len(df)
    page = df.iloc[:limit]
    return jsonify(
        {
            'ok': True,
            'columns': [str(c) for c in df.columns],
            'rows': _json_safe_records(page),
            'total_rows': total,
            'truncated': total > limit,
            'fallback': fallback_note,
        }
    )


@bp.route('/api/studio/sources', methods=['POST'])
def studio_sources():
    """Pre-flight for the studio's source picker.

    Every node on the canvas is listed, but only those that can actually hand
    the studio a table are selectable. The browser works out the static dead
    ends itself (a Visualize node with nothing connected has no payload at all);
    this endpoint answers the runtime half — has the node produced a result yet,
    is the uploaded dataset still around — so the user is told *why* a row is
    unselectable before clicking Load instead of after.

    Body: {"candidates": [{"node_id": str, "payload": {...} | null}]}
    """
    data = _json_body()
    if data is None:
        return _bad_body()
    candidates = data.get('candidates')
    if not isinstance(candidates, list):
        return jsonify({'ok': False, 'error': t('api.badRequest', what='candidates list')}), 400

    sources = []
    for item in candidates[:STUDIO_MAX_CANDIDATES]:
        item = item if isinstance(item, dict) else {}
        available, rows, reason, cols = _probe_source(item.get('payload'))
        sources.append(
            {
                'node_id': str(item.get('node_id') or ''),
                'available': available,
                'rows': rows,
                'reason': reason,
                'cols': cols,
            }
        )
    return jsonify({'ok': True, 'sources': sources})


#: An .svg served back from our own origin is a script tag with a filename, so the markup the
#: browser hands over is checked before it is written. Anything that could carry a script, an
#: event handler, an external reference or an entity declaration is REFUSED BY NAME — silently
#: "sanitizing" it would leave a file that parses differently than the bytes the user inspected.
#:
#: The scan runs on the text TWICE: as written, and after XML/HTML entity decoding. A naive
#: read-once check was bypassable with ``xlink:href="javascript&#58;alert(1)"`` — the bytes never
#: contain the literal ``javascript:``, while the XML parser the browser uses decodes it first.
#: ``&amp;#58;`` (double-encoded) is why the decode is applied twice.
SVG_FORBIDDEN = re.compile(
    r'<\s*script'
    r'|\son[a-z]+\s*='
    r'|\bhref\s*='
    r'|<\s*(!\s*(DOCTYPE|ENTITY|SYSTEM)|foreignObject|iframe|embed|object)'
    r'|\bjavascript\s*:'
    r'|\bdata\s*:\s*text/html'
    r'|\burl\s*\(\s*[\'"]?\s*(javascript|data)\s*:',
    re.IGNORECASE,
)
#: A full-canvas vector chart is tens of KB; past this the payload is a mistake, not a chart.
SVG_MAX_BYTES = 8 * 1024 * 1024


def _svg_scan_text(markup: str) -> str:
    """The markup with entity references decoded, twice, for the safety scan.

    Only the SCAN decodes: the file that is written is the bytes the caller handed over (the
    browser will decode them the same way, which is exactly why they must be judged decoded).
    """
    import html

    text = markup
    for _ in range(2):
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    return text


@bp.route('/api/studio/save-vector', methods=['POST'])
def studio_save_vector():
    """Persist an SVG chart drawn in the browser into EXPORT_DIR as a vector file."""
    data = _json_body()
    if data is None:
        return _bad_body()
    markup = str(data.get('svg') or '').strip()
    if not markup:
        return jsonify({'ok': False, 'error': t('api.badRequest', what='svg markup')}), 400
    if len(markup.encode('utf-8')) > SVG_MAX_BYTES:
        return jsonify({'ok': False, 'error': t('api.svgTooLarge', cap=SVG_MAX_BYTES)}), 400
    body = re.sub(r'^\s*<\?xml[^>]*\?>\s*', '', markup, flags=re.IGNORECASE)
    if not body.lstrip().startswith('<svg') or 'xmlns=' not in body:
        return jsonify({'ok': False, 'error': t('api.svgNotSvg')}), 400
    if not body.rstrip().endswith('</svg>'):
        return jsonify({'ok': False, 'error': t('api.svgTruncated')}), 400
    danger = SVG_FORBIDDEN.search(body) or SVG_FORBIDDEN.search(_svg_scan_text(body))
    if danger:
        return jsonify({'ok': False, 'error': t('api.svgRefused', found=danger.group(0).strip()[:40])}), 400

    name = data.get('name') or 'studio-chart'
    name = re.sub(r'\.(svg|xml)$', '', str(name), flags=re.IGNORECASE)
    filename = sanitize_filename(f'{name}-{uuid.uuid4().hex[:8]}.svg')
    from services.exports.groups import MANUAL_GROUP, ensure_group

    directory = ensure_group(paths.active().export_dir, MANUAL_GROUP)
    filepath = os.path.join(directory, filename)
    try:
        os.makedirs(directory, exist_ok=True)

        def _write_text(staged: str) -> None:
            with open(staged, 'w', encoding='utf-8') as handle:
                handle.write(markup)

        _write_chart_artifact(filepath, _write_text)
    except OSError:
        # The path is host information and this sentence is shown to the user; the traceback
        # (with the path) belongs in the log, not in the JSON response.
        logger.exception(t('misc.studio_saveFailed'))
        return jsonify({'ok': False, 'error': t('misc.studio_saveFailed')}), 500

    size = os.path.getsize(filepath)
    logger.info(t('misc.studio_saved', path=filepath, bytes=size))
    return jsonify({'ok': True, 'filename': filename, 'bytes': size})


@bp.route('/api/studio/save-pdf', methods=['POST'])
def studio_save_pdf():
    """Compile a chart's ALREADY-REGISTERED LaTeX source into a vector PDF.

    The browser sends a NAME and nothing else, and the source is read back only when the run
    ledger says this program wrote that file. A client may not hand ``xelatex`` a document of its
    own: LaTeX pulls arbitrary readable files into its output, and the resulting PDF is served
    back from our origin — so "compile what you pasted" is an information-disclosure route with a
    friendly button on it. The node's own three-line table is compiled alongside the figure when
    the ledger holds one for the same node, which is what the compile node does.
    """
    data = _json_body()
    if data is None:
        return _bad_body()
    raw = str(data.get('name') or '')
    # Both separators are folded to one before ``basename``, on purpose, on every operating system: this
    # route takes a name the BROWSER typed and looks that file up in the ledger, so a Windows-style path
    # must be refused on Linux exactly as a POSIX one is refused on Windows. A Linux filename may legally
    # contain a backslash — this route has never written one, and the check below (the name must equal what
    # ``basename`` returned) is what says so out loud instead of opening something else.
    name = os.path.basename(raw.replace('\\', '/'))
    if not name or name != raw.strip():
        return jsonify({'ok': False, 'error': t('api.pdfNeedsName')}), 400
    row = get_run_store().find_file(name)
    if row is None:
        return jsonify({'ok': False, 'error': t('api.pdfUnregistered', name=name)}), 400
    if row.get('kind') != 'latex':
        return jsonify({'ok': False, 'error': t('api.pdfWrongKind', kind=row.get('kind') or '')}), 400
    from services.exports.groups import resolve_listed_member

    figure, _group = resolve_listed_member(paths.active().export_dir, row.get('group') or '', name)
    if not figure:
        return jsonify({'ok': False, 'error': t('api.pdfMissingFile', name=name)}), 400

    job = jobs.start('chart_pdf', lambda: _compile_chart_pdf(name, figure, dict(row)), lang=get_lang())
    if job is None:
        return jsonify({'ok': False, 'error': t('report.jobBusy')}), 429
    if job['state'] == 'done':
        return jsonify(job['result']), job.get('status', 200)
    return jsonify({'ok': True, 'job': job}), 202


def _compile_chart_pdf(name: str, figure: str, row: dict) -> tuple[int, dict]:
    """The slow half: read the filed source(s) and run ``xelatex`` off the request thread."""
    root = paths.active().export_dir
    export_dir = os.path.dirname(figure) or root
    store = get_run_store()
    docs = [_read_text(figure)]
    from services.exports.groups import resolve_listed_member

    for sibling in store.files_for_run(row['run_id'], row.get('node_id') or None, 'latex_table'):
        path, _group = resolve_listed_member(root, sibling.get('group') or '', sibling['name'])
        if path:
            docs.append(_read_text(path))
    out_name = re.sub(r'\.txt$', '', name, flags=re.IGNORECASE) + '.pdf'
    out, staged = pdf.compile_pdf(pdf.compose_tex(docs), out_name, export_dir)
    if 'error' in out:
        return 500, {'ok': False, 'error': out['error']}
    group = '' if os.path.realpath(export_dir) == os.path.realpath(root) else os.path.basename(export_dir)
    store.record_file(row['run_id'], str(row.get('node_id') or ''), staged, 'pdf', group=group)
    logger.info(t('misc.chartPdfSaved', name=staged, bytes=out.get('pdf_bytes', 0)))
    return 200, {
        'ok': True,
        'filename': staged,
        'bytes': out.get('pdf_bytes', 0),
        'run_id': row['run_id'],
        'node_id': row.get('node_id') or '',
    }


@bp.route('/api/studio/save-image', methods=['POST'])
def studio_save_image():
    """Persist a chart rendered in the studio (PNG data URL) into EXPORT_DIR."""
    data = _json_body()
    if data is None:
        return _bad_body()
    image = data.get('image') or ''
    if not isinstance(image, str):
        return _bad_param('image')
    match = re.match(r'^data:image/(png|jpeg|jpg|webp);base64,(.+)$', image, re.DOTALL)
    if not match:
        return jsonify({'ok': False, 'error': t('api.badRequest', what='image data URL')}), 400

    ext = match.group(1)
    if ext == 'jpeg':
        ext = 'jpg'
    try:
        payload = base64.b64decode(match.group(2), validate=False)
    except (ValueError, TypeError) as e:
        return jsonify({'ok': False, 'error': t('api.parseFailed', err=e)}), 400
    if not payload:
        return jsonify({'ok': False, 'error': t('api.badRequest', what='empty image')}), 400
    if len(payload) > MAX_IMAGE_BYTES:
        # A full-canvas chart is a few hundred KB; anything far past the cap is
        # either a mistake or an attempt to exhaust memory.
        return jsonify({'ok': False, 'error': t('api.badRequest', what='image too large')}), 400

    name = data.get('name') or 'studio-chart'
    name = re.sub(r'\.(png|jpe?g|webp)$', '', str(name), flags=re.IGNORECASE)
    filename = sanitize_filename(f'{name}-{uuid.uuid4().hex[:8]}.{ext}')
    from services.exports.groups import MANUAL_GROUP, ensure_group

    directory = ensure_group(paths.active().export_dir, MANUAL_GROUP)
    filepath = os.path.join(directory, filename)
    try:
        os.makedirs(directory, exist_ok=True)

        def _write_bytes(staged: str) -> None:
            with open(staged, 'wb') as fh:
                fh.write(payload)

        _write_chart_artifact(filepath, _write_bytes)
    except OSError:
        logger.exception(t('misc.studio_saveFailed'))
        return jsonify({'ok': False, 'error': t('misc.studio_saveFailed')}), 500

    logger.info(t('misc.studio_saved', path=filepath, bytes=len(payload)))
    return jsonify({'ok': True, 'filename': filename, 'bytes': len(payload)})
