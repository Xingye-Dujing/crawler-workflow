"""图表渲染 Blueprint — the ``/api/visualize/*`` cluster, split out of ``app.py``.

The standalone chart door: render any registered dataset / workflow result / inline table into
an ECharts option or a server-side PNG, with the optional LaTeX figure / three-line table
produced through the same ``services.charts.outputs`` the ``visualize`` node executor uses — so
the HTTP preview and the node can never drift apart. Every dependency is reachable without
importing ``app``. Path and behaviour are unchanged.
"""

import base64
import contextlib
import logging
import os
import tempfile
import threading

import pandas as pd
from core.refs import as_bool
from flask import Blueprint, jsonify
from runtime import paths

from api.http import _bad_body, _json_body
from api.resolution import NoRunDataError, _resolve_dataframe
from i18n import t
from services.charts.outputs import build_latex_outputs
from services.charts.pdf import compile_pdf
from services.charts.registry import CHART_TYPES, LATEX_UNBUILDABLE_TYPES, with_chart_defaults
from services.charts.tikz import LatexChartService
from services.charts.visualizer import ChartConfigError, VisualizationService, chart_engine
from services.exports.groups import MANUAL_GROUP, ensure_group

logger = logging.getLogger(__name__)

bp = Blueprint('visualize', __name__)

#: At most two xelatex runs at once. A third request is refused with 429 instead of occupying
#: another Flask worker for a compile that would only make the first two slower.
_LATEX_SLOTS = threading.BoundedSemaphore(2)


@bp.route('/api/visualize/render', methods=['POST'])
def render_visualization():
    """Render a chart from any registered dataset / workflow result / inline
    data. Works for arbitrary tabular data, not just crawler output."""
    data = _json_body()
    if data is None:
        return _bad_body()
    try:
        df = _resolve_dataframe(data)
    except NoRunDataError as e:
        # A canvas nobody has run yet is expected, so answer 200 rather than a 400 the
        # browser dev console would flag red once per cell the dashboard rehydrates on a
        # cold load: ok:false + code + a localized reason the UI paints as a muted note.
        return jsonify({'ok': False, 'code': e.code, 'error': t('chart.noRunData')})
    except (KeyError, TypeError, ValueError) as e:
        return jsonify({'ok': False, 'error': str(e)}), 400

    chart_type = data.get('chart_type', 'bar')
    data = with_chart_defaults(chart_type, data)
    x_field = data.get('x_field')
    y_field = data.get('y_field')
    value_field = data.get('value_field')
    agg = data.get('agg', 'sum')
    y2_field = data.get('y2_field')
    agg2_field = data.get('agg2')
    label_field = data.get('label_field')
    stack_fields = data.get('stack_fields')
    center_node = data.get('center_node')
    model_field = data.get('model_field')
    agreement_label_field = data.get('agreement_label_field')
    id_field = data.get('id_field')
    annotations = data.get('annotations')
    title = data.get('title', '')
    tokenize = as_bool(data.get('tokenize'))
    wordcloud_style = data.get('wordcloud_style')
    emit_latex = as_bool(data.get('emit_latex'), True)
    emit_latex_table = as_bool(data.get('emit_latex_table'), True)
    latex_extra = {}
    if emit_latex or emit_latex_table:
        # Computed outside the render ``try`` because ``build_latex_outputs`` guards each branch
        # itself: a bad TikZ body must annotate the response, not 400 a chart that already rendered.
        latex_extra = build_latex_outputs(
            df,
            chart_type=chart_type,
            x_field=x_field,
            y_field=y_field,
            value_field=value_field,
            agg=agg,
            y2_field=y2_field,
            agg2_field=agg2_field,
            label_field=label_field,
            stack_fields=stack_fields,
            title=title,
            tokenize=tokenize,
            emit_latex=emit_latex,
            emit_latex_table=emit_latex_table,
            base_name=title or chart_type,
            export_dir=ensure_group(paths.active().export_dir, MANUAL_GROUP),
            log=False,
        )

    try:
        engine = chart_engine(data.get('engine'))
        if engine == 'matplotlib':
            image = VisualizationService.render_image(
                df,
                chart_type,
                x=x_field,
                y=y_field,
                value_field=value_field,
                agg=agg,
                title=title,
                annotations=annotations,
                stack_fields=stack_fields,
            )
            return jsonify({'ok': True, 'engine': 'matplotlib', 'image': image, **latex_extra})
        kw = {'tokenize': tokenize}
        if wordcloud_style:
            kw['wordcloud_style'] = wordcloud_style
        option = VisualizationService.to_echarts_option(
            df,
            chart_type,
            x=x_field,
            y=y_field,
            value_field=value_field,
            agg=agg,
            y2=y2_field,
            agg2=agg2_field,
            label_field=label_field,
            stack_fields=stack_fields,
            center_node=center_node,
            annotations=annotations,
            title=title,
            model_field=model_field,
            agreement_label_field=agreement_label_field,
            id_field=id_field,
            **kw,
        )
        return jsonify({'ok': True, 'engine': 'echarts', 'option': option, **latex_extra})
    except ChartConfigError as e:
        return jsonify({'ok': False, 'error': str(e)}), 400
    except (ValueError, KeyError, TypeError) as e:
        # e.g. matplotlib refusing a pie chart of negative values: report it as
        # a bad request instead of letting Flask return an HTML 500 (which the
        # caller cannot even json.parse()).
        logger.warning(t('misc.visualize_failed', err=e))
        return jsonify({'ok': False, 'error': str(e)}), 400


def _column_index(value, default: int) -> int:
    """Studio column positions arrive as JSON numbers; a bad one falls back, never guesses a name."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@bp.route('/api/visualize/latex-pdf', methods=['POST'])
def latex_pdf():
    """Compile the chart studio's LaTeX view without trusting browser-authored TeX.

    The studio sends its data and field positions, never a document. The TikZ source is
    regenerated here by the same service the visualize node uses, so xelatex only ever
    reads a file this program wrote — the same refusal the saved-PDF route makes.
    """
    data = _json_body()
    if data is None:
        return _bad_body()
    chart_type = str(data.get('type') or '')
    if chart_type not in CHART_TYPES:
        return jsonify({'ok': False, 'error': t('api.zenvizBadType', type=chart_type)}), 400
    if chart_type in LATEX_UNBUILDABLE_TYPES:
        return jsonify({'ok': False, 'error': t('api.zenvizNoTwin', type=chart_type)}), 400
    headers, rows = data.get('headers'), data.get('rows')
    if not isinstance(headers, list) or not headers or not isinstance(rows, list):
        return jsonify({'ok': False, 'error': t('api.zenvizNoData')}), 400
    headers = [str(h) for h in headers[:32]]
    rows = [[str(cell) for cell in row[:32]] for row in rows[:400] if isinstance(row, list)]
    try:
        df = pd.DataFrame(rows, columns=headers)
    except (ValueError, TypeError) as e:
        return jsonify({'ok': False, 'error': t('api.zenvizBadData', err=str(e))}), 400
    for name in headers:
        # A categorical column is fine — the TikZ builder writes it as a label.
        with contextlib.suppress(ValueError, TypeError):
            df[name] = pd.to_numeric(df[name], errors='raise')
    x_field = headers[_column_index(data.get('x_col'), 0) % len(headers)]
    y_cols = data.get('y_cols')
    y_cols = y_cols if isinstance(y_cols, list) else [1]
    y_field = headers[_column_index(y_cols[0] if y_cols else 1, 1) % len(headers)]
    stack_fields = ','.join(
        headers[_column_index(col, 1) % len(headers)] for col in y_cols[1:] if isinstance(col, (int, float, str))
    )
    try:
        if not _LATEX_SLOTS.acquire(blocking=False):
            return jsonify({'ok': False, 'error': t('api.zenvizBusy')}), 429
        try:
            tex = LatexChartService.to_latex_document(
                df,
                chart_type,
                x=x_field,
                y=y_field,
                stack_fields=stack_fields,
                title=str(data.get('title') or ''),
            )
            with tempfile.TemporaryDirectory(prefix='cixi-zenviz-') as out_dir:
                result, name = compile_pdf(tex, 'zenviz.pdf', out_dir)
                if 'error' in result:
                    return jsonify({'ok': False, 'error': result['error']}), 500
                with open(os.path.join(out_dir, name), 'rb') as fh:
                    payload = base64.b64encode(fh.read()).decode('ascii')
        finally:
            _LATEX_SLOTS.release()
    except (ValueError, KeyError, TypeError, OSError) as e:
        return jsonify({'ok': False, 'error': t('api.zenvizCompileFailed', err=str(e))}), 400
    return jsonify({'ok': True, 'pdf_base64': payload})
