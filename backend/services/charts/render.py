"""Render one chart spec against a resolved table.

The panel's ``/api/visualize/render`` and the ``chart.render`` operation ask the same question, so
the field extraction, the LaTeX side outputs and the engine choice live here; the callers differ
only in how they got the table (a payload, a stored dataset) and how they answer (JSON or a
named refusal). A chart that previews one way and exports another is the defect this avoids.
"""

from __future__ import annotations

import pandas as pd
from core.refs import as_bool
from runtime import paths

from services.charts.outputs import build_latex_outputs
from services.charts.registry import with_chart_defaults
from services.charts.visualizer import VisualizationService, chart_engine
from services.exports.groups import MANUAL_GROUP, ensure_group


def render(df: pd.DataFrame, spec: dict) -> dict:
    """The chart an ECharts/Matplotlib engine produces, plus the optional LaTeX side outputs.

    Returns ``{'engine': 'echarts', 'option': …}`` or ``{'engine': 'matplotlib', 'image': …}``,
    with ``latex``/``latex_table`` keys when the caller asked for them. A bad chart type, a missing
    column or an engine that refuses the data raises ``ValueError``/``KeyError``/``TypeError`` (or
    ``ChartConfigError``); the caller turns that into its own refusal.
    """
    chart_type = spec.get('chart_type', 'bar')
    data = with_chart_defaults(chart_type, spec)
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
        return {'engine': 'matplotlib', 'image': image, **latex_extra}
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
    return {'engine': 'echarts', 'option': option, **latex_extra}
