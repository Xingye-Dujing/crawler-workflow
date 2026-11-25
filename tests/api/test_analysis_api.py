"""Tests for the standalone analysis, visualization and export endpoints.

These three routes let the Analysis / Visualize / Save panels work without a
canvas at all, and they are backed by exactly the same services as the workflow
nodes — so what is worth pinning here is the HTTP contract around those
services:

* a run answers with a *new* dataset id, so its output can be charted or
  exported next, and the report says what each step removed,
* a chart spec is always JSON-safe: one bare ``NaN`` token would make the
  browser's ``JSON.parse`` reject the whole response,
* a bad spec or an unknown format is a 400 with a readable reason, never a
  traceback, and a render that fails still releases its matplotlib figure,
* a pipeline containing a sample step answers the same rows for the same input,
  so a repeated or resumed run cannot quietly change what downstream work was
  computed from,
* ML training only ever reports data problems — it never reaches a model
  server, so no transport stubbing is needed here.

The second half of this module is the parameter boundary the 分析 node stands on:
``_normalize_analysis_params`` turns the settings panel's flat strings into the
kwargs ``DataAnalysisService`` accepts. It is the only such bridge, it is called
from exactly one place, and the ``steps`` pipeline never crosses it — so every
one of its fourteen branches, and every field name the browser is allowed to
write, is pinned here.
"""

import json
import re
from pathlib import Path

import pytest
from static_assets import js_text

pytestmark = pytest.mark.api

RUN_STEPS = [
    {'op': 'drop_null', 'params': {'columns': ['score']}},
    {'op': 'drop_duplicates', 'params': {'columns': ['title']}},
]
DIRTY_RECORDS = [
    {'title': 'sanya', 'score': 3, 'city': 'Sanya'},
    {'title': 'haikou', 'score': 5, 'city': 'Haikou'},
    {'title': 'sanya', 'score': 2, 'city': 'Sanya'},
    {'title': 'boao', 'score': None, 'city': 'Boao'},
    {'title': 'xinglong', 'score': 7, 'city': 'Sanya'},
]
VIZ_RECORDS = [
    {'city': 'Sanya', 'likes': 10},
    {'city': 'Haikou', 'likes': 5},
    {'city': 'Sanya', 'likes': 7},
]


def _labeled_records(count: int = 12) -> list:
    """Balanced two-class text, which is the minimum a fit will accept."""
    return [
        {
            'text': f'lovely place number {i}' if i % 2 == 0 else f'awful crowd number {i}',
            'label': 'pos' if i % 2 == 0 else 'neg',
        }
        for i in range(count)
    ]


class TestAnalysisRun:
    def test_run_returns_a_new_dataset_and_a_step_report(self, client, paste):
        source_id = paste(DIRTY_RECORDS, name='dirty.csv')
        body = client.post('/api/analysis/run', json={'dataset_id': source_id, 'steps': RUN_STEPS}).get_json()
        assert body['ok'] is True
        assert body['row_count'] == 3
        # A cleaned table is a dataset of its own, so it stays addressable.
        assert body['dataset_id'] != source_id
        assert [step['op'] for step in body['report']] == ['drop_null', 'drop_duplicates']
        assert [(s['rows_before'], s['rows_after'], s['rows_removed']) for s in body['report']] == [
            (5, 4, 1),
            (4, 3, 1),
        ]
        assert [row['title'] for row in body['preview']] == ['sanya', 'haikou', 'xinglong']

        detail = client.get(f'/api/data/datasets/{body["dataset_id"]}').get_json()['dataset']
        assert detail['source'] == 'analysis'
        assert detail['name'] == 'cleaned'
        assert detail['row_count'] == 3

    def test_run_accepts_inline_records_and_no_steps(self, client):
        body = client.post('/api/analysis/run', json={'data': DIRTY_RECORDS, 'steps': []}).get_json()
        assert body['ok'] is True
        assert body['row_count'] == 5
        assert body['report'] == []

    def test_a_model_step_without_a_model_is_refused_by_name(self, client):
        """This door has no transport, cancellation or answer cache to lend. It used to answer
        ``ok:true`` while writing a first-text excerpt into a column called 摘要, which reads as
        a model summary; the refusal names the step instead."""
        response = client.post(
            '/api/analysis/run',
            json={
                'data': [
                    {'cluster': 0, '正文': 'alpha'},
                    {'cluster': 0, '正文': 'beta'},
                    {'cluster': 1, '正文': 'gamma'},
                ],
                'steps': [
                    {
                        'op': 'cluster_label',
                        'params': {
                            'group_col': 'cluster',
                            'text_col': '正文',
                            'summary_col': '摘要',
                            'on_fail': 'fallback',
                        },
                    }
                ],
            },
        )
        assert response.status_code == 400
        body = response.get_json()
        assert body['ok'] is False
        assert 'cluster_label' in body['error']

    def test_run_rejects_a_step_it_does_not_know(self, client, paste):
        dataset_id = paste(DIRTY_RECORDS, name='unknown-op.csv')
        response = client.post(
            '/api/analysis/run',
            json={'dataset_id': dataset_id, 'steps': [{'op': 'flatten_strings', 'params': {}}]},
        )
        assert response.status_code == 400
        body = response.get_json()
        assert body['ok'] is False
        assert 'Unknown analysis operation: flatten_strings' in body['error']

    def test_run_reports_a_filter_it_cannot_evaluate(self, client, paste):
        """``filter_rows`` with a text bound raises the service's own readable
        error, which the handler turns into a 400."""
        dataset_id = paste(DIRTY_RECORDS, name='bad-filter.csv')
        response = client.post(
            '/api/analysis/run',
            json={
                'dataset_id': dataset_id,
                'steps': [{'op': 'filter_rows', 'params': {'column': 'score', 'op': 'gt', 'value': 'high'}}],
            },
        )
        assert response.status_code == 400
        assert 'needs a numeric value' in response.get_json()['error']

    def test_run_needs_something_to_work_on(self, client):
        response = client.post('/api/analysis/run', json={'steps': RUN_STEPS})
        assert response.status_code == 400
        assert 'No data source provided' in response.get_json()['error']

    # ``join_tables`` is the one step whose parameters the *node* executor
    # supplies (the right-hand table comes from the second connection), so a
    # direct API call can never complete it — the handler answers 400 with the
    # reason rather than escaping run_pipeline's TypeError as a 500.
    def test_run_answers_a_readable_error_for_an_incomplete_join(self, client, paste):
        dataset_id = paste(DIRTY_RECORDS, name='join-me.csv')
        response = client.post(
            '/api/analysis/run',
            json={
                'dataset_id': dataset_id,
                'steps': [{'op': 'join_tables', 'params': {'how': 'left', 'left_on': 'city', 'right_on': 'city'}}],
            },
        )
        assert response.status_code == 400

    def test_run_answers_a_readable_error_for_an_incomplete_anti_join(self, client, paste):
        """内容去重 needs the second table too — an API caller cannot supply one, so the
        refusal names it rather than escaping as a TypeError (a 500 the panel cannot read)."""
        dataset_id = paste(DIRTY_RECORDS, name='dedupe-me.csv')
        response = client.post(
            '/api/analysis/run',
            json={
                'dataset_id': dataset_id,
                'steps': [{'op': 'anti_join', 'params': {'left_on': 'city', 'right_on': 'city'}}],
            },
        )
        assert response.status_code == 400
        assert 'anti_join' in response.get_json()['error']

    def test_run_can_feed_the_next_endpoint(self, client, paste):
        """The id it returns really is a dataset the rest of the API accepts."""
        source_id = paste(DIRTY_RECORDS, name='chain.csv')
        cleaned = client.post('/api/analysis/run', json={'dataset_id': source_id, 'steps': RUN_STEPS}).get_json()
        preview = client.post('/api/data/preview', json={'dataset_id': cleaned['dataset_id']}).get_json()
        assert preview['total_rows'] == 3
        inspect = client.post('/api/data/inspect', json={'dataset_id': cleaned['dataset_id']}).get_json()['report']
        assert inspect['duplicate_rows'] == 0


class TestSampleStepIsReproducible:
    """A sample step used to ride the process-wide RNG, so two runs of one input
    disagreed — the one thing the engine promises it never does (a resumed run
    re-reads rows an expensive downstream step was already paid for). The seed is
    now derived from the frame, and an explicit one still wins.
    """

    SAMPLE_STEPS = [{'op': 'sample_rows', 'params': {'n': 6}}]
    SEEDABLE_STEPS = [{'op': 'sample_rows', 'params': {'n': 6, 'seed': 11}}]
    FRAC_STEPS = [{'op': 'sample_rows', 'params': {'frac': 0.5}}]

    @staticmethod
    def _many_records(count: int = 40) -> list:
        # Every title is distinct, so a different sample is visible as a
        # different list rather than hiding behind repeated values.
        return [{'title': f'row-{i}', 'score': i % 7} for i in range(count)]

    @pytest.mark.parametrize(
        'steps', [SAMPLE_STEPS, SEEDABLE_STEPS, FRAC_STEPS], ids=['derived seed', 'explicit seed', 'frac']
    )
    def test_two_runs_of_one_input_answer_the_same_rows(self, client, paste, steps):
        records = self._many_records()
        dataset_id = paste(records, name='sample-me.csv')
        payload = {'dataset_id': dataset_id, 'steps': steps}
        first = client.post('/api/analysis/run', json=payload).get_json()
        second = client.post('/api/analysis/run', json=payload).get_json()
        assert first['ok'] is True and second['ok'] is True
        assert first['row_count'] == second['row_count'] == (6 if steps[0]['params'].get('n') else 20)
        titles = [row['title'] for row in second['preview']]
        assert titles == [row['title'] for row in first['preview']]
        # A sample really happened: it is neither the head nor the whole input.
        assert titles != [record['title'] for record in records[: len(titles)]]

    def test_the_pipeline_itself_is_deterministic_for_the_same_frame(self):
        """run_pipeline is pure — the same goes for the seed it derives."""
        import pandas as pd

        from services.analysis.pipeline import DataAnalysisService, _stable_seed

        records = self._many_records()
        df = pd.DataFrame(records)
        first, _ = DataAnalysisService.run_pipeline(df, self.SAMPLE_STEPS)
        second, _ = DataAnalysisService.run_pipeline(df, self.SAMPLE_STEPS)
        assert first.equals(second)
        # Copying the frame must not change the answer: the seed describes the
        # data, not the object identity or the order the tests happened to run in.
        copied, _ = DataAnalysisService.run_pipeline(df.copy(), self.SAMPLE_STEPS)
        assert copied.equals(first)
        # And it is *derived from* the data, so another input lands elsewhere in
        # the seed space instead of every frame sharing one fixed draw.
        other = pd.DataFrame(records[::-1])
        assert _stable_seed(other) != _stable_seed(df)

    def test_an_explicit_seed_overrides_the_derived_one(self):
        import pandas as pd

        from services.analysis.pipeline import DataAnalysisService

        df = pd.DataFrame(self._many_records())
        derived, _ = DataAnalysisService.run_pipeline(df, self.SAMPLE_STEPS)
        seeded, _ = DataAnalysisService.run_pipeline(df, self.SEEDABLE_STEPS)
        assert seeded['title'].tolist() != derived['title'].tolist()
        # Same seed, same rows — that is the whole point of exposing it.
        again, _ = DataAnalysisService.run_pipeline(df, self.SEEDABLE_STEPS)
        assert again.equals(seeded)


class TestVisualizeRender:
    def test_bar_chart_option_is_json_safe_and_aggregated(self, client, paste):
        dataset_id = paste(VIZ_RECORDS, name='viz.csv')
        response = client.post(
            '/api/visualize/render',
            json={'dataset_id': dataset_id, 'chart_type': 'bar', 'x_field': 'city', 'y_field': 'likes', 'agg': 'sum'},
        )
        body = response.get_json()
        assert body['ok'] is True and body['engine'] == 'echarts'
        option = body['option']
        assert option['series'][0]['type'] == 'bar'
        # The axis keeps the table's order — Sanya is the first row — rather than sorting the
        # categories, which is what re-ordered a phase axis into 一次爆发期 first.
        assert option['xAxis']['data'] == ['Sanya', 'Haikou']
        assert option['series'][0]['data'] == [17, 5]
        # Re-parsing with a strict parser is what the browser does.
        assert json.loads(json.dumps(option)) == option

    def test_a_renderer_that_was_not_chosen_is_refused_by_name(self, client, paste):
        """An ``engine`` off the option list used to render via the browser library and
        report ``echarts`` as if picked. The named refusal is the point (#187)."""
        dataset_id = paste(VIZ_RECORDS, name='viz-engine.csv')
        for bogus in ('mpl', 'Matplotlib', 'matplotlibx'):
            response = client.post(
                '/api/visualize/render',
                json={
                    'dataset_id': dataset_id,
                    'chart_type': 'bar',
                    'x_field': 'city',
                    'y_field': 'likes',
                    'engine': bogus,
                },
            )
            assert response.status_code == 400
            assert 'engine' in response.get_json()['error']
        # The valid spellings still answer, so the refusal is about the unknown name only.
        assert (
            client.post(
                '/api/visualize/render',
                json={
                    'dataset_id': dataset_id,
                    'chart_type': 'bar',
                    'x_field': 'city',
                    'y_field': 'likes',
                    'engine': 'matplotlib',
                },
            ).get_json()['engine']
            == 'matplotlib'
        )

        dataset_id = paste([{'city': 'Sanya', 'likes': None}, {'city': 'Haikou', 'likes': 4}], name='holes.csv')
        response = client.post(
            '/api/visualize/render',
            json={
                'dataset_id': dataset_id,
                'chart_type': 'bar',
                'x_field': 'city',
                'y_field': 'likes',
                'agg': 'mean',
            },
        )
        # A bare ``NaN`` token is valid for Python but fatal for JSON.parse.
        assert b'NaN' not in response.data
        # ``mean`` of an all-missing group is genuinely undefined, unlike a sum. The cells follow
        # the row order the paste arrived in: Sanya (no likes at all) first, then Haikou.
        assert response.get_json()['option']['series'][0]['data'] == [None, 4.0]

    def test_counting_rows_needs_only_a_category_field(self, client, paste):
        dataset_id = paste(VIZ_RECORDS, name='count.csv')
        option = client.post(
            '/api/visualize/render',
            json={'dataset_id': dataset_id, 'chart_type': 'pie', 'x_field': 'city'},
        ).get_json()['option']
        assert option['series'][0]['type'] == 'pie'
        assert {entry['name'] for entry in option['series'][0]['data']} == {'Haikou', 'Sanya'}

    def test_the_share_chart_normalises_each_period_and_is_plumbed_end_to_end(self, client, paste):
        """`stack_fields` is a NEW render payload key; the service draws it (pinned in
        test_visualization), but only an endpoint test proves app.py actually forwards it,
        so a dropped plumb is not a silent empty figure the panel believes it asked for."""
        shares = [
            {'period': '发酵期', 'pos': 10, 'neu': 20, 'neg': 70},
            {'period': '爆发期', 'pos': 30, 'neu': 40, 'neg': 30},
        ]
        dataset_id = paste(shares, name='shares.csv')
        option = client.post(
            '/api/visualize/render',
            json={
                'dataset_id': dataset_id,
                'chart_type': 'stack_pct',
                'x_field': 'period',
                'stack_fields': 'pos,neu,neg',
            },
        ).get_json()['option']
        assert len(option['series']) == 3
        assert option['yAxis']['max'] == 100
        # Each period adds to 100%, and the axis keeps the table's own phase order.
        assert option['xAxis']['data'] == ['发酵期', '爆发期']
        for i in range(2):
            total = sum(series['data'][i] for series in option['series'])
            assert round(total, 1) == 100.0, total

    def test_a_share_chart_without_its_columns_is_a_readable_400(self, client, paste):
        dataset_id = paste(VIZ_RECORDS, name='no-stack.csv')
        response = client.post(
            '/api/visualize/render',
            json={'dataset_id': dataset_id, 'chart_type': 'stack_pct', 'x_field': 'city'},
        )
        assert response.status_code == 400
        assert 'stacked fields' in response.get_json()['error']

    def test_emit_latex_returns_the_source_and_files_a_downloadable_txt(self, client, paste, data_root):
        """emit_latex is on by default: the render answers with the LaTeX source AND stores a
        ``.txt`` in the exports dir, which the exports browser downloads by name."""
        dataset_id = paste(VIZ_RECORDS, name='ltx.csv')
        body = client.post(
            '/api/visualize/render',
            json={
                'dataset_id': dataset_id,
                'chart_type': 'bar',
                'x_field': 'city',
                'y_field': 'likes',
                'agg': 'sum',
                'title': 'ltxfig',
            },
        ).get_json()
        assert body['ok'] is True
        assert '\\documentclass[border=6pt]{standalone}' in body['latex']
        assert body['latex_file'] == 'ltxfig.txt'
        written = data_root / 'data' / 'exports' / '_手动导出' / 'ltxfig.txt'
        assert written.exists() and '\\addplot' in written.read_text(encoding='utf-8')
        dl = client.get('/api/exports/download?name=ltxfig.txt')
        assert dl.status_code == 200

    def test_the_three_line_table_can_be_turned_off_on_its_own(self, client, paste, data_root):
        """Both add-ons default ON now, so an off-box is what proves the switch, not its absence:
        untick the table and only the figure files, while the figure stays on."""
        dataset_id = paste(VIZ_RECORDS, name='ltxtab.csv')
        off = client.post(
            '/api/visualize/render',
            json={
                'dataset_id': dataset_id,
                'chart_type': 'bar',
                'x_field': 'city',
                'y_field': 'likes',
                'agg': 'sum',
                'emit_latex_table': False,
            },
        ).get_json()
        assert 'latex_table' not in off, 'the table must not appear once its box is unticked'
        assert 'latex' in off, 'unticking the table must not drop the figure'
        on = client.post(
            '/api/visualize/render',
            json={
                'dataset_id': dataset_id,
                'chart_type': 'bar',
                'x_field': 'city',
                'y_field': 'likes',
                'agg': 'sum',
                'title': 'ltxtab',
                'emit_latex_table': True,
            },
        ).get_json()
        assert '\\toprule' in on['latex_table'] and '\\bottomrule' in on['latex_table']
        assert (data_root / 'data' / 'exports' / '_手动导出' / 'ltxtab-表.txt').exists()

    def test_turning_both_latex_add_ons_off_emits_nothing(self, client, paste):
        dataset_id = paste(VIZ_RECORDS, name='ltxoff.csv')
        body = client.post(
            '/api/visualize/render',
            json={
                'dataset_id': dataset_id,
                'chart_type': 'bar',
                'x_field': 'city',
                'y_field': 'likes',
                'agg': 'sum',
                'emit_latex': False,
                'emit_latex_table': False,
            },
        ).get_json()
        assert body['ok'] is True and 'latex' not in body and 'latex_file' not in body
        assert 'latex_table' not in body and 'latex_table_file' not in body

    def test_an_unexecuted_node_answers_friendly_not_a_crash(self, client):
        """The board rehydrates every cell on a cold load, so a node nobody has run must answer
        200 + code ``no_run_data`` + a readable reason — never a 400 whose raw KeyError string
        (with its spurious quotes) lands in the cell and lights up the browser console once per
        cell. The status is the point: this is an expected empty state, not a request failure."""
        response = client.post(
            '/api/visualize/render',
            json={'node_id': 'node-never-run', 'chart_type': 'bar', 'x_field': 'a', 'y_field': 'b'},
        )
        assert response.status_code == 200, 'an expected empty render must not read as a failure'
        body = response.get_json()
        assert body['ok'] is False
        assert body['code'] == 'no_run_data'
        assert 'No tabular result' not in body['error'], 'the internal reference string must not reach the UI'

    @pytest.mark.parametrize(
        ('spec', 'expected'),
        [
            ({'chart_type': 'treemap', 'x_field': 'city'}, 'Unsupported chart type: treemap'),
            ({'chart_type': 'bar'}, 'requires a category field (x)'),
            ({'chart_type': 'bar', 'x_field': 'nope'}, 'Field not found in the data: nope'),
            ({'chart_type': 'scatter', 'x_field': 'city'}, 'Scatter chart requires both x and y fields'),
        ],
    )
    def test_a_bad_chart_spec_is_a_readable_400(self, client, paste, spec, expected):
        dataset_id = paste(VIZ_RECORDS, name='bad-spec.csv')
        payload = {'dataset_id': dataset_id, **spec}
        response = client.post('/api/visualize/render', json=payload)
        assert response.status_code == 400
        assert expected in response.get_json()['error']

    def test_matplotlib_engine_returns_a_png_data_uri(self, client, paste):
        dataset_id = paste(VIZ_RECORDS, name='image.csv')
        body = client.post(
            '/api/visualize/render',
            json={
                'dataset_id': dataset_id,
                'engine': 'matplotlib',
                'chart_type': 'bar',
                'x_field': 'city',
                'y_field': 'likes',
                'title': 'likes by city',
            },
        ).get_json()
        assert body['ok'] is True
        assert body['engine'] == 'matplotlib'
        assert body['image'].startswith('data:image/png;base64,')
        assert len(body['image']) > 1000

    def test_a_failed_render_does_not_leave_its_figure_open(self, client, paste):
        """matplotlib holds every figure it opens until something closes it, so
        a chart that failed *after* creating one used to leak it — and the UI
        retries charts, so the leak grew with every click. The renderer now
        closes in a ``finally``, the error path included.
        """
        import matplotlib.pyplot as plt

        # A pie cannot be drawn over a negative sum, which is exactly the
        # failure that arrives after plt.subplots() has opened the figure.
        negative = [{'city': 'Sanya', 'likes': -5}, {'city': 'Haikou', 'likes': 7}]
        dataset_id = paste(negative, name='negative.csv')
        base = {'dataset_id': dataset_id, 'engine': 'matplotlib', 'x_field': 'city', 'y_field': 'likes'}
        open_before = set(plt.get_fignums())

        for _ in range(3):
            response = client.post('/api/visualize/render', json={**base, 'chart_type': 'pie'})
            assert response.status_code == 400, response.get_json()
            assert set(plt.get_fignums()) == open_before, 'a failed render leaked its figure'

        assert client.post('/api/visualize/render', json={**base, 'chart_type': 'bar'}).get_json()['ok'] is True
        assert set(plt.get_fignums()) == open_before, 'a successful render leaked its figure'

    # The five chart types below had never been answered by a test. Each one has
    # its own required-field rule and its own series shape, so "the panel offers
    # it" and "it renders" were separate claims until now.
    RICH_RECORDS = [
        {'city': '三亚', 'district': '海棠区', 'likes': 10, 'text': '三亚的海滩很美'},
        {'city': '三亚', 'district': '天涯区', 'likes': 4, 'text': '海风和阳光都不错'},
        {'city': '海口', 'district': '海棠区', 'likes': 7, 'text': '骑楼老街值得逛'},
        {'city': '海口', 'district': '龙华区', 'likes': 2, 'text': '海口早茶很好吃'},
    ]

    @pytest.mark.parametrize(
        'spec, series_type',
        [
            ({'chart_type': 'box', 'x_field': 'city', 'y_field': 'likes'}, 'boxplot'),
            (
                {'chart_type': 'heatmap', 'x_field': 'city', 'y_field': 'district', 'value_field': 'likes'},
                'heatmap',
            ),
            (
                {'chart_type': 'sankey', 'x_field': 'city', 'y_field': 'district', 'value_field': 'likes'},
                'sankey',
            ),
            ({'chart_type': 'map', 'x_field': 'city', 'value_field': 'likes'}, 'map'),
            ({'chart_type': 'wordcloud', 'x_field': 'city', 'value_field': 'likes'}, 'wordCloud'),
        ],
    )
    def test_each_chart_type_builds_its_own_series(self, client, paste, spec, series_type):
        dataset_id = paste(self.RICH_RECORDS, name='rich.csv')
        body = client.post('/api/visualize/render', json={'dataset_id': dataset_id, **spec}).get_json()
        assert body['ok'] is True, body
        assert body['option']['series'][0]['type'] == series_type

    def test_a_word_cloud_can_segment_the_text_instead_of_counting_labels(self, client, paste):
        dataset_id = paste(self.RICH_RECORDS, name='rich.csv')
        plain = client.post(
            '/api/visualize/render',
            json={'dataset_id': dataset_id, 'chart_type': 'wordcloud', 'x_field': 'city', 'value_field': 'likes'},
        ).get_json()
        segmented = client.post(
            '/api/visualize/render',
            json={'dataset_id': dataset_id, 'chart_type': 'wordcloud', 'x_field': 'text', 'tokenize': True},
        ).get_json()
        assert plain['ok'] is True and segmented['ok'] is True
        # Without jieba the vocabulary is the four city labels; with it, words
        # that exist only inside the sentences appear.
        assert {entry['name'] for entry in plain['option']['series'][0]['data']} == {'三亚', '海口'}
        names = {entry['name'] for entry in segmented['option']['series'][0]['data']}
        assert '海滩' in names or '骑楼' in names, names

    def test_wordcloud_style_only_changes_the_text_style(self, client, paste):
        dataset_id = paste(self.RICH_RECORDS, name='rich.csv')
        base = {'dataset_id': dataset_id, 'chart_type': 'wordcloud', 'x_field': 'text', 'tokenize': True}
        vibrant = client.post('/api/visualize/render', json={**base, 'wordcloud_style': 'vibrant'}).get_json()
        assert vibrant['ok'] is True
        # An unknown style name must not lose the chart: it falls back.
        fallback = client.post('/api/visualize/render', json={**base, 'wordcloud_style': 'not-a-style'}).get_json()
        assert fallback['ok'] is True
        assert len(fallback['option']['series'][0]['data']) == len(vibrant['option']['series'][0]['data'])

    def test_a_heatmap_aggregates_the_value_field_per_cell(self, client, paste):
        dataset_id = paste(self.RICH_RECORDS, name='rich.csv')
        body = client.post(
            '/api/visualize/render',
            json={
                'dataset_id': dataset_id,
                'chart_type': 'heatmap',
                'x_field': 'city',
                'y_field': 'district',
                'value_field': 'likes',
                'agg': 'sum',
            },
        ).get_json()
        assert body['ok'] is True
        option = body['option']
        assert option['xAxis']['data'] == ['三亚', '海口']
        # An empty combination is stored as 0, not as a hole, so the colour scale
        # spans 0..the real maximum.
        cells = {tuple(entry[:2]): entry[2] for entry in option['series'][0]['data']}
        assert [option['visualMap']['min'], option['visualMap']['max']] == [0, 10]
        assert 10 in cells.values(), cells
        assert 0 in cells.values(), 'city x district pairs with no row still get a cell'

    def test_a_map_needs_only_a_region_column(self, client, paste):
        dataset_id = paste(self.RICH_RECORDS, name='rich.csv')
        body = client.post(
            '/api/visualize/render',
            json={'dataset_id': dataset_id, 'chart_type': 'map', 'x_field': 'city', 'value_field': 'likes'},
        ).get_json()
        assert body['ok'] is True
        assert {entry['name'] for entry in body['option']['series'][0]['data']} == {'三亚', '海口'}

    def test_unrenderable_specs_for_the_new_types_are_readable_400s(self, client, paste):
        dataset_id = paste(self.RICH_RECORDS, name='rich.csv')
        cases = {
            'box': 'Box plot requires',
            'heatmap': 'Heatmap requires two category fields',
            'sankey': 'Sankey diagram requires',
            'map': 'Map chart requires',
            'wordcloud': 'Word cloud requires',
        }
        for chart_type, expected in cases.items():
            response = client.post('/api/visualize/render', json={'dataset_id': dataset_id, 'chart_type': chart_type})
            assert response.status_code == 400, (chart_type, response.get_json())
            assert expected in response.get_json()['error'], (chart_type, response.get_json())


class TestExportSave:
    def test_csv_export_lands_in_the_isolated_export_dir(self, client, paste, data_root):
        dataset_id = paste(VIZ_RECORDS, name='export.csv')
        body = client.post(
            '/api/export/save',
            json={'dataset_id': dataset_id, 'filename': 'api-export', 'format': 'csv'},
        ).get_json()
        assert body['ok'] is True
        assert body['format'] == 'csv'
        assert body['rows'] == 3
        written = data_root / 'data' / 'exports' / '_手动导出' / 'api-export.csv'
        # The answer names the file it wrote, inside the isolated export dir.
        assert Path(body['path']) == written
        assert written.exists()
        text = written.read_text(encoding='utf-8-sig')
        assert text.splitlines()[0] == 'city,likes'
        assert len(text.strip().splitlines()) == 4

    def test_json_export_is_strict_json(self, client, paste, data_root):
        dataset_id = paste([{'city': 'Sanya', 'likes': None}], name='export-json.csv')
        body = client.post(
            '/api/export/save',
            json={'dataset_id': dataset_id, 'filename': 'api-export.json', 'format': 'json'},
        ).get_json()
        assert body['format'] == 'json'
        raw = (data_root / 'data' / 'exports' / '_手动导出' / 'api-export.json').read_text(encoding='utf-8')
        assert 'NaN' not in raw
        assert json.loads(raw) == [{'city': 'Sanya', 'likes': None}]

    def test_the_format_is_inferred_from_the_filename(self, client, paste, data_root):
        dataset_id = paste(VIZ_RECORDS, name='infer.csv')
        body = client.post('/api/export/save', json={'dataset_id': dataset_id, 'filename': 'inferred.txt'}).get_json()
        assert body['format'] == 'txt'
        assert (data_root / 'data' / 'exports' / '_手动导出' / 'inferred.txt').exists()

    def test_an_unsupported_format_is_a_400(self, client, paste):
        dataset_id = paste(VIZ_RECORDS, name='bad-format.csv')
        response = client.post('/api/export/save', json={'dataset_id': dataset_id, 'format': 'toml'})
        assert response.status_code == 400
        assert 'Unsupported export format: toml' in response.get_json()['error']

    def test_export_resolves_a_workflow_node_by_id(self, client, app_module):
        app_module.execution_state['results'] = {'node-4': [{'city': 'Sanya', 'likes': 1}]}
        body = client.post('/api/export/save', json={'node_id': 'node-4', 'filename': 'from-node', 'format': 'csv'})
        assert body.status_code == 200
        assert body.get_json()['rows'] == 1


class TestMlTraining:
    # Fitting the default pipeline used to die while *saving* it (the TF-IDF
    # hooks were unpicklable lambdas). They are module-level functions now, so
    # the full train → persist → report path is expected to work.
    def test_training_reports_what_it_fitted(self, client, paste, tmp_path, monkeypatch):
        """The fit is real scikit-learn, so only the model directory is moved
        out of the repository; no model server is contacted."""
        from analyzers import ml_base

        monkeypatch.setattr(ml_base, 'MODEL_DIR', str(tmp_path))
        dataset_id = paste(_labeled_records(), name='labeled.csv')
        body = client.post(
            '/api/analysis/train',
            json={'dataset_id': dataset_id, 'model_type': 'emotion', 'text_column': 'text', 'label_column': 'label'},
        ).get_json()
        assert body == {
            'ok': True,
            'model_type': 'emotion',
            'trained_on': 12,
            'labels': ['neg', 'pos'],
            'label_count': 2,
        }
        assert (tmp_path / 'emotion.pkl').exists()

    def test_the_label_column_is_answered_per_model_and_not_by_a_ternary(self, client, paste, tmp_path, monkeypatch):
        """``label_column`` used to default to ``'emotion'`` whatever was being trained, and
        the browser compensated with ``modelType === 'emotion' ? 'emotion' : 'tendency'`` —
        two opinions, one of which was about to be wrong for the third classifier: a
        `sentiment` train would have fitted itself from the tendency column and reported
        success. The server now reads the same table that decides what ``mode='ml'`` loads.
        """
        from analyzers import ml_base

        monkeypatch.setattr(ml_base, 'MODEL_DIR', str(tmp_path))
        records = []
        for label in ('positive', 'negative'):
            for i in range(6):
                records.append(
                    {
                        '正文': f'很好 开心 漂亮 {i} {label}',
                        'sentiment': label,
                        'tendency': label,
                        'emotion': label,
                    }
                )
        dataset_id = paste(records, name='three-labels.csv')
        for model_type in ('emotion', 'tendency', 'sentiment'):
            body = client.post(
                '/api/analysis/train',
                json={'dataset_id': dataset_id, 'model_type': model_type, 'text_column': '正文'},
            ).get_json()
            assert body['ok'] is True, body
            assert body['model_type'] == model_type
            assert body['labels'] == ['negative', 'positive'], model_type
            assert (tmp_path / f'{model_type}.pkl').exists(), model_type

    def test_sentiment_is_an_allowed_model_type_at_all(self, client, paste):
        """``_ML_MODEL_TYPES`` is derived from the analyzer classes, so a name the panel can
        send must be a name the route accepts — otherwise the train button is a 400.

        One row is enough to prove it, because of the ORDER the route checks in: a refused
        ``model_type`` and a missing column both answer before the row-count floor. Getting
        “至少要 10 行标注” back means the name was accepted AND 正文/sentiment were found.
        """
        dataset_id = paste([{'正文': 'x', 'sentiment': 'positive'}], name='one.csv')
        body = client.post('/api/analysis/train', json={'dataset_id': dataset_id, 'model_type': 'sentiment'}).get_json()
        assert body['ok'] is False
        error = str(body['error'])
        assert 'model_type' not in error and 'sentiment' not in error, f'the name or its column was refused: {error}'
        assert '10' in error or 'labelled' in error.lower() or '标注' in error, error

    @pytest.mark.parametrize('bogus', ['../../evil', 'Matplotlib', 'mpl', ''])
    def test_a_model_name_that_chooses_a_file_is_refused_by_name(self, client, paste, tmp_path, monkeypatch, bogus):
        """``model_type`` became ``MODEL_DIR/<name>.pkl`` and was read back with joblib,
        so a traversal wrote (then loaded) an arbitrary pickle. It must be refused by
        name and must never reach the filesystem (#187)."""
        from analyzers import ml_base

        monkeypatch.setattr(ml_base, 'MODEL_DIR', str(tmp_path))
        dataset_id = paste(_labeled_records(), name='evil-model.csv')
        response = client.post(
            '/api/analysis/train',
            json={'dataset_id': dataset_id, 'model_type': bogus, 'text_column': 'text', 'label_column': 'label'},
        )
        assert response.status_code == 400
        assert 'model_type' in response.get_json()['error']
        # Nothing was fitted, so no file exists — not in MODEL_DIR, not via ``..``.
        assert list(tmp_path.glob('*.pkl')) == []
        assert list(tmp_path.iterdir()) == []

    @pytest.mark.parametrize(
        ('text_column', 'label_column'),
        [('missing_text', 'label'), ('text', 'missing_label')],
    )
    def test_a_column_that_is_not_there_is_named_in_the_error(self, client, paste, text_column, label_column):
        dataset_id = paste(_labeled_records(), name='columns.csv')
        response = client.post(
            '/api/analysis/train',
            json={'dataset_id': dataset_id, 'text_column': text_column, 'label_column': label_column},
        )
        assert response.status_code == 400
        missing = text_column if text_column.startswith('missing') else label_column
        assert f'No such column in the data: {missing}' in response.get_json()['error']

    def test_too_few_labelled_rows_says_how_many_it_needs(self, client, paste):
        dataset_id = paste(_labeled_records(4), name='thin.csv')
        response = client.post(
            '/api/analysis/train',
            json={'dataset_id': dataset_id, 'text_column': 'text', 'label_column': 'label'},
        )
        assert response.status_code == 400
        assert 'At least 10 labelled rows' in response.get_json()['error']

    def test_one_class_only_is_reported_as_a_data_problem(self, client, paste, tmp_path, monkeypatch):
        from analyzers import ml_base

        monkeypatch.setattr(ml_base, 'MODEL_DIR', str(tmp_path))
        records = [{'text': f'text number {i}', 'label': 'pos'} for i in range(12)]
        dataset_id = paste(records, name='one-class.csv')
        response = client.post(
            '/api/analysis/train',
            json={'dataset_id': dataset_id, 'text_column': 'text', 'label_column': 'label'},
        )
        assert response.status_code == 400
        assert 'pos' in response.get_json()['error']

    def test_an_ordinary_account_may_not_overwrite_the_shared_model_dir(self, client, paste, tmp_path, monkeypatch):
        """A fit lands in the MACHINE-level ``MODEL_DIR`` — every account's next
        ``mode='ml'`` run loads the same ``.pkl`` — so an ordinary account training one
        rewrites what every OTHER account computes from. Same machine-level write
        ``/api/settings`` and ``/api/lexicon`` guard, same 403 (and no file written)."""

        from runtime import account_context
        from runtime.account_context import Account

        from analyzers import ml_base

        monkeypatch.setattr(ml_base, 'MODEL_DIR', str(tmp_path))
        monkeypatch.setattr('services.accounts.service.accounts_mode', lambda: True)
        dataset_id = paste(_labeled_records(), name='poison.csv')
        with account_context.use(Account('u_reader', 'reader', 'user')):
            response = client.post(
                '/api/analysis/train',
                json={
                    'dataset_id': dataset_id,
                    'model_type': 'emotion',
                    'text_column': 'text',
                    'label_column': 'label',
                },
            )
        assert response.status_code == 403
        assert list(tmp_path.glob('*.pkl')) == [], 'a refused train must never reach the model dir'

    def test_the_admin_still_trains_in_accounts_mode(self, client, paste, monkeypatch):
        """The gate exists for ordinary accounts only: an admin's request passes it.

        The gate itself is asked directly: a request for a synthetic admin account then meets the
        store registry, which (correctly) refuses an account nobody created. The permission
        question is what this case is about, and ``_train_refusal`` is its only answer.
        """
        import api.analysis as analysis_module
        from runtime import account_context
        from runtime.account_context import Account

        monkeypatch.setattr('services.accounts.service.accounts_mode', lambda: True)
        with client.application.test_request_context('/api/analysis/train', method='POST'):
            with account_context.use(Account('u_aaaaaaaaaaab', 'admin', 'admin')):
                assert analysis_module._train_refusal() is None
            with account_context.use(Account('u_aaaaaaaaaaac', 'reader', 'user')):
                refusal = analysis_module._train_refusal()
        assert refusal is not None and refusal[1] == 403


class TestPanelParamsReachTheOperator:
    """The Settings panel stores flat strings; the normalizer is the only bridge
    to the operator's kwargs, and three of its fields used to fall off the edge
    of that bridge. A dropped parameter is not a missing feature — it is the
    operator silently doing the OTHER thing while the panel shows a choice.
    """

    @staticmethod
    def _normalize(op, **params):
        from services.analysis.params import normalize_analysis_params

        return normalize_analysis_params(op, params)

    def test_drop_null_how_survives(self):
        assert self._normalize('drop_null', columns='a, b', how='all') == {'columns': ['a', 'b'], 'how': 'all'}
        # An unset how stays the documented default instead of vanishing.
        assert self._normalize('drop_null', columns='a')['how'] == 'any'

    def test_fill_null_method_survives_and_blank_means_use_the_value(self):
        filled = self._normalize('fill_null', columns='a', value='0', method='ffill')
        assert filled == {'columns': ['a'], 'value': '0', 'method': 'ffill'}
        assert 'method' not in self._normalize('fill_null', columns='a', value='0', method='  ')

    def test_a_threshold_of_zero_is_forwarded_not_swallowed_by_the_default(self):
        """A rate/threshold's ``0`` is a real rule ("flag any movement", "draw every edge"), so it
        must reach the step; a BLANK box keeps the documented default, so this stays blank-safe."""
        assert self._normalize('alert', alert_streak='3', alert_swing='0')['swing'] == 0.0
        assert self._normalize('alert', alert_streak='3', alert_heating='0')['heating'] == 0.0
        assert self._normalize('alert', alert_streak='3', alert_volume_floor='0')['volume_floor'] == 0.0
        assert self._normalize('topic_flow', flow_min_similarity='0')['min_similarity'] == 0.0
        # blank → the same defaults the old ``or`` produced, so an untouched form is unchanged
        assert self._normalize('alert', alert_streak='3', alert_swing='  ')['swing'] == 0.2
        assert self._normalize('topic_flow')['min_similarity'] == 0.5

    def test_a_count_of_zero_still_falls_back_to_its_default(self):
        """Counts keep the ``or`` convention the code documents: 0 consecutive steps / 0 periods
        ahead is "not configured", so the default holds rather than a degenerate zero."""
        assert self._normalize('alert', alert_streak='0')['streak'] == 2
        assert self._normalize('forecast', forecast_horizon='0')['horizon'] == 3

    def test_bins_is_a_count_or_a_list_of_edges(self):
        counted = self._normalize('bin_column', column='score', bins='4')
        assert counted['bins'] == 4 and 'labels' not in counted
        edged = self._normalize('bin_column', column='score', bins='0, 60, 80, 100', bin_labels='低, 中, 高')
        assert edged['bins'] == [0.0, 60.0, 80.0, 100.0]
        assert edged['labels'] == ['低', '中', '高'] and edged['new_col'] == ''

    def test_edges_with_junk_keep_the_numbers(self):
        assert self._normalize('bin_column', column='s', bins='0, oops, 60')['bins'] == [0.0, 60.0]

    def test_the_wired_params_actually_change_the_output(self):
        """Normalizing into a kwarg nobody consumes would pass every test above,
        so the effect is checked end to end through the real pipeline."""
        import pandas as pd

        from services.analysis.pipeline import DataAnalysisService

        rows = [{'a': 1, 'b': None}, {'a': None, 'b': 2}, {'a': 3, 'b': 4}]

        def _drop(how):
            params = self._normalize('drop_null', columns='a, b', how=how)
            return DataAnalysisService.run_pipeline(pd.DataFrame(rows), [{'op': 'drop_null', 'params': params}])[0]

        any_null, all_null = _drop('any'), _drop('all')
        assert len(any_null) == 1 and len(all_null) == 3, 'how must decide whether one or every cell drops the row'

        scored = pd.DataFrame([{'score': value} for value in (10, 55, 70, 95)])
        binned = DataAnalysisService.run_pipeline(
            scored,
            [
                {
                    'op': 'bin_column',
                    'params': dict(
                        self._normalize('bin_column', column='score', bins='0, 60, 100', bin_labels='低, 高'),
                        new_col='档',
                    ),
                }
            ],
        )[0]
        # run_pipeline hands back a DataFrame, and iterating one yields column
        # names — the values have to be read out of the column.
        assert [str(value) for value in binned['档']] == ['低', '低', '高', '高']


# ─── parameter normalization ───────────────────────────────────────────

# One realistic panel payload per operation, and the exact kwargs the operator
# must receive for it. The browser stores every field as a flat string (a
# comma-separated list, '' for "left empty"), so this table *is* the boundary
# between the 分析 node's settings form and ``DataAnalysisService``.
#
# The op names are keys, never a list: the cases are parametrized over the
# Python registry, so an operator added to the service shows up here as a
# KeyError instead of an untested branch.
NORMALIZED = {
    'drop_null': (
        {'columns': '名称, 城市', 'how': 'all'},
        {'columns': ['名称', '城市'], 'how': 'all'},
    ),
    'fill_null': (
        {'columns': '名称', 'value': '未知', 'method': 'ffill'},
        {'columns': ['名称'], 'value': '未知', 'method': 'ffill'},
    ),
    'drop_duplicates': ({'columns': '名称', 'mode': 'normalized'}, {'columns': ['名称'], 'mode': 'normalized'}),
    'dedupe_similar': ({'column': '名称', 'max_distance': '2'}, {'column': '名称', 'max_distance': 2}),
    'semantic_dedupe': (
        {'column': '名称', 'model': 'BAAI/bge-small-zh-v1.5', 'threshold': '0.9'},
        {'column': '名称', 'model': 'BAAI/bge-small-zh-v1.5', 'threshold': 0.9},
    ),
    'similar_to': (
        {'column': '名称', 'model': 'BAAI/bge-small-zh-v1.5', 'query': '好', 'top_k': '3'},
        {'column': '名称', 'model': 'BAAI/bge-small-zh-v1.5', 'query': '好', 'top_k': 3},
    ),
    'extract_time': (
        {'column': '城市', 'time_new_col': '天', 'time_part': 'date'},
        {'column': '城市', 'new_col': '天', 'part': 'date'},
    ),
    'bin_time': (
        {
            'column': '城市',
            'phase_edges': '2024-05-01, 2024-05-08',
            'phase_labels': '前',
            'phase_order_col': '阶段序号',
        },
        {
            'column': '城市',
            'new_col': '阶段',
            'edges': ['2024-05-01', '2024-05-08'],
            'labels': ['前'],
            'order_new_col': '阶段序号',
        },
    ),
    'topic_model': (
        {'column': '城市', 'n_topics': '3', 'topic_topn': '4', 'topic_max_features': '500'},
        {'column': '城市', 'n_topics': 3, 'topn': 4, 'max_features': 500, 'method': 'auto'},
    ),
    'suggest_stages': (
        {'column': '城市', 'stages_min_days': '4', 'stages_max_windows': '3', 'stages_peak_ratio': '3'},
        {'column': '城市', 'min_days': 4, 'max_windows': 3, 'peak_ratio': 3.0},
    ),
    'sentiment_evolution': (
        {
            'column': '城市',
            'label_col': 'emotion',
            'index_new_col': 'idx',
            'score_col': 'score',
            'evolution_order_col': '阶段序号',
        },
        {
            'column': '城市',
            'label_col': 'emotion',
            'new_col': 'idx',
            'score_col': 'score',
            'order_col': '阶段序号',
        },
    ),
    'topic_map': (
        {'column': '城市', 'n_topics': '3', 'topic_topn': '4', 'topic_max_features': '500'},
        {'column': '城市', 'n_topics': 3, 'topn': 4, 'max_features': 500, 'method': 'auto'},
    ),
    'topic_salience': (
        {'column': '城市', 'n_topics': '3', 'topic_topn': '12', 'topic_lambda': '0.5', 'topic_max_features': '500'},
        {'column': '城市', 'n_topics': 3, 'topn': 12, 'relevance': 0.5, 'max_features': 500, 'method': 'auto'},
    ),
    'topic_label': (
        {
            'label_words_col': '词',
            'label_samples_col': '样本',
            'label_summary_col': '概括',
            'label_on_fail': 'blank',
            'label_max_topics': '5',
        },
        {'words_col': '词', 'samples_col': '样本', 'summary_col': '概括', 'on_fail': 'blank', 'max_topics': 5},
    ),
    'cluster_review': (
        {
            'review_group_col': '簇号',
            'review_label_col': '簇标签',
            'review_name_col': '术语',
            'review_freq_col': '词频',
            'review_summary_col': '前沿',
            'review_on_fail': 'blank',
            'review_max_groups': '4',
            'review_members': '5',
        },
        {
            'group_col': '簇号',
            'label_col': '簇标签',
            'name_col': '术语',
            'freq_col': '词频',
            'first_col': '首年',
            'last_col': '末年',
            'summary_col': '前沿',
            'members': 5,
            'on_fail': 'blank',
            'max_groups': 4,
        },
    ),
    'cluster_label': (
        {
            'cluster_group_col': '簇',
            'cluster_text_col': '内容',
            'cluster_summary_col': '概述',
            'cluster_on_fail': 'blank',
            'cluster_max_groups': '3',
            'cluster_sample_n': '2',
        },
        {
            'group_col': '簇',
            'text_col': '内容',
            'summary_col': '概述',
            'on_fail': 'blank',
            'max_groups': 3,
            'sample_n': 2,
        },
    ),
    'topic_by_stage': (
        {
            'column': '城市',
            'stage_col': '期',
            'stage_order_col': '日期',
            'stage_topic_counts': '2, 3',
            'topic_topn': '4',
            'topic_max_features': '500',
            'topic_sample_n': '2',
            'word_source': 'lda',
        },
        {
            'column': '城市',
            'stage_col': '期',
            'order_col': '日期',
            'topics': ['2', '3'],
            'topn': 4,
            'max_features': 500,
            'sample_n': 2,
            'word_source': 'lda',
            'method': 'auto',
        },
    ),
    'topic_timeline': (
        {
            'timeline_stage_col': '期',
            'timeline_topic_col': '主题',
            'timeline_words_col': '词',
            'timeline_size_col': '行数',
            'timeline_order_col': '日期',
            'timeline_overlap': '0.7',
        },
        {
            'stage_col': '期',
            'topic_col': '主题',
            'words_col': '词',
            'size_col': '行数',
            'order_col': '日期',
            'min_overlap': 0.7,
        },
    ),
    'topic_flow': (
        {
            'flow_stage_col': '期',
            'flow_topic_col': '主题',
            'flow_words_col': '词',
            'flow_weights_col': '权重',
            'flow_order_col': '日期',
            'flow_label_col': '主题概括',
            'flow_min_similarity': '0.6',
        },
        {
            'stage_col': '期',
            'topic_col': '主题',
            'words_col': '词',
            'weights_col': '权重',
            'order_col': '日期',
            'label_col': '主题概括',
            'min_similarity': 0.6,
        },
    ),
    'topic_coherence': (
        {
            'column': '城市',
            'coherence_min_topics': '3',
            'coherence_max_topics': '6',
            'topic_topn': '4',
            'coherence_max_documents': '50',
            'topic_max_features': '500',
        },
        {
            'column': '城市',
            'topn': 4,
            'min_topics': 3,
            'max_topics': 6,
            'max_documents': 50,
            'max_features': 500,
        },
    ),
    'cooccur': (
        {'column': '城市', 'cooccur_topn': '12', 'cooccur_min_count': '3', 'cooccur_window': '5'},
        {'column': '城市', 'topn': 12, 'min_count': 3, 'window': 5},
    ),
    'reply_graph': (
        {
            'reply_author_col': '人',
            'reply_floor_col': '层',
            'reply_parent_col': '父',
            'reply_article_col': '文',
        },
        {'author_col': '人', 'floor_col': '层', 'parent_floor_col': '父', 'article_col': '文'},
    ),
    'compare_platform': (
        {'compare_platform_col': '平台', 'compare_value_col': '分数', 'compare_agg': 'sum'},
        {'platform_col': '平台', 'value_col': '分数', 'agg': 'sum'},
    ),
    'forecast': (
        {
            'forecast_period_col': '期',
            'forecast_value_col': '指数',
            'forecast_method': 'holt',
            'forecast_horizon': '2',
            'forecast_window': '4',
            'forecast_alpha': '0.4',
            'forecast_beta': '0.2',
            'forecast_min_periods': '5',
        },
        {
            'column': '期',
            'value_col': '指数',
            'method': 'holt',
            'horizon': 2,
            'window': 4,
            'min_periods': 5,
            'alpha': 0.4,
            'beta': 0.2,
        },
    ),
    'alert': (
        {
            'alert_period_col': '期',
            'alert_index_col': '指数',
            'alert_intensity_col': '强度',
            'alert_volume_col': '数量',
            'alert_streak': '3',
            'alert_swing': '0.3',
            'alert_heating': '0.25',
            'alert_volume_floor': '0.5',
        },
        {
            'column': '期',
            'index_col': '指数',
            'intensity_col': '强度',
            'volume_col': '数量',
            'streak': 3,
            'swing': 0.3,
            'heating': 0.25,
            'volume_floor': 0.5,
        },
    ),
    'filter_rows': (
        {'column': '城市', 'op': 'not_in', 'value': '北京, 上海'},
        {'column': '城市', 'op': 'not_in', 'value': '北京, 上海', 'keep': 'keep'},
    ),
    'select_columns': ({'columns': '名称,城市'}, {'columns': ['名称', '城市']}),
    'rename_columns': ({'rename_from': '名称', 'rename_to': '标题'}, {'mapping': {'名称': '标题'}}),
    'strip_whitespace': ({'columns': ' 名称 , 城市'}, {'columns': ['名称', '城市']}),
    'convert_type': ({'column': '序号', 'dtype': 'int'}, {'column': '序号', 'dtype': 'int'}),
    'sort_rows': ({'column': '序号', 'ascending': 'false'}, {'column': '序号', 'ascending': False}),
    'sample_rows': ({'n': '3', 'frac': '', 'seed': '7'}, {'n': 3, 'frac': None, 'seed': 7}),
    'contingency': (
        {'row_col': '场景', 'col_col': '主张'},
        {'row_col': '场景', 'col_col': '主张'},
    ),
    'split_table': (
        {
            'mode': 'ratio',
            'ratios': '0.6,0.4',
            'shard_column': 'P',
            'shuffle': 'false',
            'seed': '7',
        },
        {
            'mode': 'ratio',
            'shard_count': 0,
            'ratios': '0.6,0.4',
            'shard_column': 'P',
            'shuffle': False,
            'seed': 7,
        },
    ),
    'groupby_agg': (
        {'group_col': '城市', 'agg_col': '序号', 'agg_func': 'mean', 'group_order_col': '序号'},
        {'group_col': '城市', 'agg_col': '序号', 'agg_func': 'mean', 'order_col': '序号'},
    ),
    'join_tables': (
        {'join_how': 'inner', 'left_on': '城市', 'right_on': '城市'},
        {'how': 'inner', 'left_on': '城市', 'right_on': '城市'},
    ),
    'anti_join': (
        {
            'left_on': '城市',
            'right_on': '城市',
            'match_mode': 'text',
            'keep_mode': 'keep',
            'ignore_case': 'true',
            'max_distance': '6',
            'swap_tables': 'true',
        },
        {
            'left_on': '城市',
            'right_on': '城市',
            'mode': 'text',
            'keep': 'keep',
            'ignore_case': True,
            'max_distance': 6,
            'swap_tables': True,
        },
    ),
    'column_calc': ({'new_col': '两倍', 'expr': '序号 * 2'}, {'new_col': '两倍', 'expr': '序号 * 2'}),
    'bin_column': (
        {'column': '序号', 'bins': '0, 40, 80', 'bin_labels': '低, 中, 高', 'bin_new_col': '档'},
        {'column': '序号', 'new_col': '档', 'bins': [0.0, 40.0, 80.0], 'labels': ['低', '中', '高']},
    ),
}

# What a step with an empty form answers with — the state of a node the user
# dragged onto the canvas and never configured.
BLANK_FORM = {
    'drop_null': {'columns': [], 'how': 'any'},
    'fill_null': {'columns': [], 'value': None},
    'drop_duplicates': {'columns': None, 'mode': 'exact'},
    'dedupe_similar': {'column': ''},
    'semantic_dedupe': {'column': '', 'model': ''},
    'similar_to': {'column': '', 'query': '', 'model': ''},
    'filter_rows': {'column': '', 'op': 'eq', 'value': None, 'keep': 'keep'},
    'select_columns': {'columns': []},
    'rename_columns': {'mapping': {}},
    'strip_whitespace': {'columns': []},
    'convert_type': {'column': '', 'dtype': 'str'},
    'sort_rows': {'column': '', 'ascending': True},
    'sample_rows': {'n': None, 'frac': None},
    'contingency': {'row_col': '', 'col_col': ''},
    'split_table': {
        'mode': 'auto',
        'shard_count': 0,
        'ratios': '',
        # The gate is authoritative: an untouched box is refused by name, not defaulted.
        'shard_column': '',
        'shuffle': False,
        'seed': None,
    },
    'groupby_agg': {'group_col': '', 'agg_col': '', 'agg_func': 'sum'},
    'join_tables': {'how': 'left', 'left_on': '', 'right_on': ''},
    'anti_join': {
        'left_on': '',
        'right_on': '',
        'mode': 'trim',
        'keep': 'exclude',
        'ignore_case': False,
        'swap_tables': False,
    },
    'column_calc': {'new_col': '', 'expr': ''},
    'bin_column': {'column': '', 'new_col': ''},
    # The four event-study steps. ``extract_time``/``bin_time``/``topic_model`` take a
    # column and then have defaults of their own; ``sentiment_evolution`` is refused on a
    # blank column like the rest, but names the LABEL column too once one is given.
    'extract_time': {'column': '', 'new_col': '日期', 'part': 'date'},
    'bin_time': {'column': '', 'new_col': '阶段', 'edges': [], 'labels': []},
    'suggest_stages': {'column': ''},
    'topic_model': {'column': '', 'n_topics': 5, 'topn': 10, 'method': 'auto'},
    # ``topics`` stays empty on purpose: an untouched 每阶段主题数 box is a missing choice, and
    # the step refuses it by that name rather than modelling five topics nobody asked for.
    'topic_by_stage': {
        'column': '',
        'stage_col': '阶段',
        'topics': [],
        'topn': 10,
        'sample_n': 5,
        'word_source': 'tfidf',
        'method': 'auto',
    },
    'topic_map': {'column': '', 'n_topics': 5, 'topn': 6, 'method': 'auto'},
    'topic_salience': {'column': '', 'n_topics': 5, 'topn': 30, 'method': 'auto'},
    'topic_label': {
        'words_col': 'feature_words',
        'summary_col': '主题概括',
        'samples_col': 'sample_texts',
        'on_fail': 'abort',
        'max_topics': 30,
    },
    'cluster_review': {
        'group_col': '聚类',
        'label_col': '聚类标签',
        'name_col': '节点',
        'freq_col': '频次',
        'first_col': '首年',
        'last_col': '末年',
        'summary_col': '簇综述',
        'members': 12,
        'on_fail': 'abort',
        'max_groups': 60,
    },
    'cluster_label': {
        'group_col': 'cluster',
        'text_col': '正文',
        'summary_col': '摘要',
        'on_fail': 'abort',
        'max_groups': 60,
        'sample_n': 8,
    },
    # The three reads that follow the staged model fall back to the column names
    # ``topic_by_stage`` writes, so an untouched form is the hand-off. The order column and
    # the numbers are omitted when blank: the first is a choice the step cannot make for the
    # user, the others are the step's own signature defaults.
    'topic_timeline': {'stage_col': 'stage', 'words_col': 'feature_words', 'size_col': 'doc_n', 'topic_col': 'topic'},
    'topic_flow': {
        'stage_col': 'stage',
        'topic_col': 'topic',
        'words_col': 'feature_words',
        'weights_col': 'weights',
        'min_similarity': 0.5,
    },
    'topic_coherence': {'column': '', 'topn': 10},
    'cooccur': {'column': '', 'topn': 30},
    'reply_graph': {
        'author_col': '评论者',
        'floor_col': '楼层',
        'parent_floor_col': '父楼层',
        'article_col': '文章URL',
    },
    'compare_platform': {'platform_col': 'platform', 'value_col': '', 'agg': 'mean'},
    # Both look-forward steps name the columns 情感演化曲线 writes, so an untouched form is the
    # hand-off. The two smoothing factors and the two optional alert signals are omitted when
    # blank: they are choices, not defaults to fall back on.
    'forecast': {
        'column': 'period',
        'value_col': 'sentiment_index',
        'method': 'moving_average',
        'horizon': 3,
        'window': 3,
        'min_periods': 4,
    },
    'alert': {
        'column': 'period',
        'index_col': 'sentiment_index',
        'streak': 2,
        'swing': 0.2,
        'heating': 0.15,
        'volume_floor': 0.6,
    },
    'sentiment_evolution': {'column': '', 'new_col': 'sentiment_index'},
}

# The values this repository uses for "the user typed nothing sensible".
JUNK = ['', '   ', 'abc', 1e400, -5, 999999, None, [], ['a', ' b ', ''], {'k': 1}, True, 0]

CLEAN_TABLE = [
    {'名称': '甲', '序号': 3, '城市': '北京'},
    {'名称': '乙', '序号': 5, '城市': '上海'},
    {'名称': '丙', '序号': 1, '城市': '广州'},
    {'名称': '丁', '序号': 4, '城市': '北京'},
]


def _normalize(op: str, params: dict) -> dict:
    from services.analysis.params import normalize_analysis_params

    return normalize_analysis_params(op, params)


def _analysis_plugin():
    from nodes.executors import analysis

    return analysis


def _registry() -> list:
    from services.analysis.pipeline import DataAnalysisService

    return sorted(DataAnalysisService._operations())


def _refused_when_blank() -> list:
    """The steps that need a column, a new name or a rename pair to do anything.

    Read off the gate's own table rather than pasted: this file used to keep its own
    tuple of these names, and ``tests/unit/analysis/test_data_analysis.py`` fails any file that
    does — a list of operation names is a copy that can disagree with the registry
    while still passing every test that uses it.
    """
    from services.analysis.pipeline import STEP_PARAMS

    return sorted(
        name for name, spec in STEP_PARAMS.items() if spec.get('one') or spec.get('nonblank') or spec.get('mapping')
    )


def _inert_when_blank() -> list:
    """The steps allowed to do nothing when their form is blank — 留空=全部 and friends.

    The two-table steps are left out (``matching.STEP_TWO_TABLE``): the node executor, not
    the normalizer, is the only caller that can supply their other table, so a blank form
    there is a refusal rather than a harmless no-op.
    """
    from services.analysis.matching import STEP_TWO_TABLE
    from services.analysis.pipeline import STEP_PARAMS

    refused = set(_refused_when_blank())
    return sorted(name for name in STEP_PARAMS if name not in refused and name not in STEP_TWO_TABLE)


# ─── what the browser's settings panel actually writes ─────────────────
#
# The panel is generated by ``renderAnalysisSettings`` in js/panels/node-analysis.js: one block
# per operation, each block writing its fields back with ``updateParam`` or
# ``renderParamInput/Select/Checkbox``. Reading those field names out of the file
# is what lets the contract below be checked in both directions — and it is why
# no test here needs its own list of operation names.

SETTINGS_JS = Path(__file__).resolve().parents[2] / 'backend' / 'static' / 'js' / 'panels' / 'node-analysis.js'
_PANEL_FUNCTION = 'renderAnalysisSettings'
_OP_CONDITION = re.compile(r"if \(op === '([a-z_]+)'\) \{|if \((\[[^\]]*\])\.indexOf\(op\) >= 0\) \{")
_PANEL_CALL = re.compile(r'(updateParam|renderParam\w*)\s*\(')


def _call_arguments(text: str, open_index: int) -> list:
    """The top-level arguments of the call whose ``(`` sits at ``open_index``."""
    depth = 0
    quote = None
    current = []
    arguments = []
    for position in range(open_index + 1, len(text)):
        char = text[position]
        if quote:
            if char == quote:
                quote = None
            current.append(char)
        elif char in '\'"':
            quote = char
            current.append(char)
        elif char in '([':
            depth += 1
            current.append(char)
        elif char in ')]':
            if depth == 0:
                arguments.append(''.join(current).strip())
                return arguments
            depth -= 1
            current.append(char)
        elif char == ',' and depth == 0:
            arguments.append(''.join(current).strip())
            current = []
        else:
            current.append(char)
    raise AssertionError('unbalanced call in the analysis panel')


def _panel_blocks() -> list:
    """``[(ops, [field, …]), …]`` for every block of the analysis settings panel.

    ``ops`` is ``None`` for the part that renders whatever the operation is — the
    步骤 dropdown itself.
    """
    text = js_text('panels/settings.js')
    header = f'function {_PANEL_FUNCTION}(nodeId, p) {{'
    start = text.index(header)
    opening = text.index('{', start)
    depth = 0
    for position in range(opening, len(text)):
        if text[position] == '{':
            depth += 1
        elif text[position] == '}':
            depth -= 1
            if depth == 0:
                body = text[opening + 1 : position]
                break
    else:
        raise AssertionError('the analysis settings panel is unbalanced')
    # Inline handlers escape their quotes for the attribute; drop the escapes so
    # the field names read as ordinary string literals.
    body = body.replace("\\'", "'")
    conditions = list(_OP_CONDITION.finditer(body))
    # With every operation declared in its manifest the body is only the operation picker.
    blocks = [(None, body[: conditions[0].start()])] if conditions else [(None, body)]
    for index, match in enumerate(conditions):
        stop = conditions[index + 1].start() if index + 1 < len(conditions) else len(body)
        ops = [match.group(1)] if match.group(1) else re.findall(r"'([^']*)'", match.group(2))
        blocks.append((ops, body[match.end() : stop]))
    out = []
    for ops, chunk in blocks:
        fields = []
        for call in _PANEL_CALL.finditer(chunk):
            arguments = _call_arguments(chunk, call.end() - 1)
            # updateParam(nodeId, field, …) / renderParamX(nodeId, p, field, …)
            slot = 1 if call.group(1) == 'updateParam' else 2
            if len(arguments) > slot:
                field = re.fullmatch(r"'([A-Za-z_]\w*)'", arguments[slot])
                if field:
                    fields.append(field.group(1))
        out.append((ops, fields))
    return out


def _panel_fields(op: str) -> set:
    """Every field written for ``op`` — an operation can appear in more than one
    block (``drop_null`` shares the 列 field with four others and then adds its own
    ``how``), so the blocks are unioned rather than searched for a first hit.

    A migrated operation declares its boxes in its manifest (``OperatorManifest.panel``),
    served as ``operator_entries()['panel']``; the JS has no block for it any more.
    """
    from capabilities_kernel import registry as kernel

    entry = next((row for row in kernel.operator_entries() if row['id'] == op), None)
    if entry and entry.get('panel'):
        return {
            box['key']
            for box in entry['panel']
            if box.get('control') not in ('note', 'roles', 'live') and str(box.get('canonical') or '')
        }
    fields = set()
    for ops, written in _panel_blocks():
        if ops and op in ops:
            fields.update(written)
    return fields


def _ops_writing(field: str) -> list:
    """Every registered operation whose panel block writes ``field``."""
    return sorted(op for op in _registry() if field in _panel_fields(op))


class TestNormalizedKwargs:
    """All fourteen branches, including the ten that had never been asserted.

    A dropped key here is not a missing feature: the operator keeps its own
    default, so the panel still shows the choice the crawl never received. That
    is how ``how`` turned every 任一为空 crawl into 全部为空.
    """

    def test_the_table_covers_every_registered_operation(self):
        assert set(NORMALIZED) == set(_registry()) == set(BLANK_FORM)

    @pytest.mark.parametrize('op', sorted(NORMALIZED))
    def test_the_panel_payload_becomes_exactly_these_kwargs(self, app_module, op):
        params, expected = NORMALIZED[op]
        assert _normalize(op, params) == expected

    @pytest.mark.parametrize('op', sorted(BLANK_FORM))
    def test_an_untouched_form_becomes_exactly_these_kwargs(self, app_module, op):
        assert _normalize(op, {}) == BLANK_FORM[op]

    @pytest.mark.parametrize(
        ('op, cleared'),
        [
            ('convert_type', {'column': '', 'dtype': ''}),
            ('fill_null', {'columns': [], 'value': ''}),
            ('filter_rows', {'column': '', 'op': '', 'value': '', 'keep': 'keep'}),
            ('groupby_agg', {'group_col': '', 'agg_col': '', 'agg_func': ''}),
            ('join_tables', {'how': '', 'left_on': '', 'right_on': ''}),
        ],
    )
    def test_a_cleared_field_is_not_an_absent_one_for_five_fields(self, app_module, op, cleared):
        """CURRENT behaviour, pinned on purpose. Five fields are read with
        ``params.get(key, DEFAULT)``, which only fires when the key is *missing*;
        the panel writes ``''`` as soon as the user deletes what was in the box, so
        a cleared ``op`` is refused by name and a cleared ``value`` fills with the
        empty string. The fields that go through ``or`` instead (``how``, ``method``,
        ``n``, ``frac``, ``seed``, ``bins``, ``bin_labels``) read the two states the
        same way — that inconsistency is what a workflow file has to guess about.

        ``ascending`` used to be on this list. A switch has no third position to
        preserve, so it is now read by ``as_bool``, for which a cleared box is exactly
        the untouched one: the direction the panel still shows.
        """
        blank = BLANK_FORM[op]
        cleared_form = {
            'value': '',
            'op': '',
            'dtype': '',
            'agg_func': '',
            'join_how': '',
            'method': '',
        }
        assert _normalize(op, cleared_form) == cleared
        assert cleared != blank, f'{op} does not distinguish a cleared field from an absent one'

    def test_a_cleared_switch_is_the_untouched_switch(self, app_module):
        """The one parameter deliberately moved out of the list above."""
        assert _normalize('sort_rows', {'column': '序号', 'ascending': ''}) == _normalize(
            'sort_rows', {'column': '序号'}
        )
        assert _normalize('sort_rows', {'column': '序号'})['ascending'] is True

    def test_a_cleared_number_is_not_a_zero_row_count(self, app_module):
        """The contrast that makes the six above survivable: the numeric fields all
        read a blank as "not configured", so clearing 行数 keeps every row — typing
        ``0`` into it is the only way to ask for none.
        """
        assert _normalize('sample_rows', {'n': '', 'frac': '', 'seed': ''}) == {
            'n': None,
            'frac': None,
        }
        assert _normalize('sample_rows', {'n': '0'})['n'] == 0
        # An int 0 is falsy, so it is read as "the field was never written".
        assert _normalize('sample_rows', {'n': 0})['n'] is None

    def test_an_unknown_operation_gets_no_kwargs_and_is_refused_by_name(self, app_module, client, paste):
        """``return {}`` is the normalizer's last line, so a mistyped op arrives at
        the pipeline with nothing attached — which is only safe because the
        pipeline refuses the *name* rather than defaulting to some operator.
        """
        assert _normalize('drop_rows', {'columns': 'a'}) == {}
        dataset_id = paste(CLEAN_TABLE, name='unknown-step.csv')
        response = client.post(
            '/api/analysis/run',
            json={'dataset_id': dataset_id, 'steps': [{'op': 'drop_rows', 'params': {}}]},
        )
        assert response.status_code == 400
        assert 'Unknown analysis operation: drop_rows' in response.get_json()['error']

    @pytest.mark.parametrize('op', _inert_when_blank())
    def test_an_untouched_form_never_destroys_a_row(self, app_module, op):
        """The safety half of the defaults: an unconfigured step that can mean
        "every column" may be a no-op, it may not be a filter. ``join_tables`` is
        excluded because the node executor — not the normalizer — is the only caller
        that can supply its right-hand table.
        """
        import pandas as pd

        from services.analysis.pipeline import DataAnalysisService

        frame = pd.DataFrame(CLEAN_TABLE)
        result, report = DataAnalysisService.run_pipeline(frame, [{'op': op, 'params': _normalize(op, {})}])
        assert len(result) == len(frame), f'{op} dropped rows it was never asked to drop'
        assert report[0]['rows_removed'] == 0

    @pytest.mark.parametrize('op', _refused_when_blank())
    def test_an_untouched_form_that_names_nothing_is_refused_by_that_name(self, app_module, op):
        """The other half of the same guarantee, and the one the old test could not
        state: a step missing the thing it operates on is not "harmless", it is a
        green light on work that did not happen. The refusal names the parameter, so
        the panel knows which box to go back to.
        """
        import pandas as pd

        from services.analysis.pipeline import DataAnalysisService, UnknownOperationError

        frame = pd.DataFrame(CLEAN_TABLE)
        params = _normalize(op, {})
        with pytest.raises(UnknownOperationError) as excinfo:
            DataAnalysisService.run_pipeline(frame, [{'op': op, 'params': params}])
        assert op in str(excinfo.value), str(excinfo.value)

    def test_the_two_halves_cover_every_step(self):
        """Nothing may fall between them, and the split is not a preference: it is
        read off the gate, so a step whose spec changes moves between the halves on
        its own.
        """
        from services.analysis.matching import STEP_TWO_TABLE
        from services.analysis.pipeline import STEP_PARAMS

        registry = set(_registry())
        assert set(_inert_when_blank()) | set(_refused_when_blank()) | set(STEP_TWO_TABLE) == registry
        assert set(STEP_PARAMS) == registry, 'the gate and this test disagree about which steps exist'
        # The refused half is what the panel can actually leave blank on purpose.
        assert set(_refused_when_blank()) <= set(BLANK_FORM), 'a refused step has no blank form to test'

    def test_join_tables_alone_cannot_be_completed_and_answers_400(self, app_module, client, paste):
        """The normalizer's join kwargs are deliberately incomplete; the missing
        ``other_df`` is a caller error with a reason, never a 500 traceback.
        """
        dataset_id = paste(CLEAN_TABLE, name='half-a-join.csv')
        steps = [{'op': 'join_tables', 'params': _normalize('join_tables', {})}]
        response = client.post('/api/analysis/run', json={'dataset_id': dataset_id, 'steps': steps})
        assert response.status_code == 400
        assert 'other_df' in response.get_json()['error']


class TestJunkInTheStringFields:
    """The list-and-text fields, fed everything this repo calls junk.

    ``columns`` is the one field with a parser (a comma-separated form value or a
    real JSON list), and its contract is: always a list of non-empty stripped
    names, whatever arrives. That the names exist is not the parser's business —
    the pipeline gate refuses a list naming a column this table does not have, in
    :meth:`test_a_name_that_is_not_a_column_is_refused_instead_of_widening_the_step`.
    """

    @pytest.mark.parametrize('junk', JUNK)
    @pytest.mark.parametrize('op', [op for op in _ops_writing('columns') if op != 'drop_duplicates'])
    def test_columns_is_always_a_list_of_stripped_names(self, app_module, op, junk):
        out = _normalize(op, {'columns': junk})
        assert isinstance(out['columns'], list)
        assert all(isinstance(name, str) and name == name.strip() and name for name in out['columns'])

    @pytest.mark.parametrize('junk', JUNK)
    def test_an_empty_selection_for_drop_duplicates_is_sent_as_no_subset(self, app_module, junk):
        """The one list field that does not arrive as a list: ``columns or None``,
        because pandas reads ``subset=None`` as "the whole row" — which is what an
        empty box means, and what an empty list would not.
        """
        names = _normalize('select_columns', {'columns': junk})['columns']
        assert _normalize('drop_duplicates', {'columns': junk})['columns'] == (names or None)

    @pytest.mark.parametrize(
        ('junk, expected'),
        [
            ('', []),
            ('   ', []),
            ('abc', ['abc']),
            ('a, b', ['a', 'b']),
            ('a ,, b ', ['a', 'b']),
            (None, []),
            ([], []),
            (['a', ' b ', ''], ['a', 'b']),
            (0, []),
            (False, []),
            (True, ['True']),
            (-5, ['-5']),
            (1e400, ['inf']),
            (123, ['123']),
            ({'k': 1}, ["{'k': 1}"]),
        ],
    )
    def test_the_measured_reading_of_the_columns_field(self, app_module, junk, expected):
        """A number or a boolean is *stringified into a column name* — the reason
        ``False``/``0`` answer ``[]`` (they are falsy, so "blank") while ``True``
        asks for a column called ``True``. Pinned as-is: a caller that sends a
        non-string should be refused, not reinterpreted.
        """
        assert _normalize('select_columns', {'columns': junk}) == {'columns': expected}

    def test_a_name_that_is_not_a_column_is_refused_instead_of_widening_the_step(self, client, paste):
        """The service used to drop names it could not find, an empty selection meant
        "no subset", and 任一为空 then read *every* column — so a typo in 列名 deleted
        more rows than the one it named. The pipeline gate refuses the name now, which
        is the answer a person can act on.
        """
        records = [{'a': 1, 'b': None}, {'a': 2, 'b': 3}]
        dataset_id = paste(records, name='typo.csv')
        named = client.post(
            '/api/analysis/run',
            json={'dataset_id': dataset_id, 'steps': [{'op': 'drop_null', 'params': {'columns': ['a']}}]},
        ).get_json()
        assert named['row_count'] == 2, named
        typo = client.post(
            '/api/analysis/run',
            json={'dataset_id': dataset_id, 'steps': [{'op': 'drop_null', 'params': {'columns': ['nope']}}]},
        )
        assert typo.status_code == 400, typo.get_json()
        error = typo.get_json()['error']
        assert 'nope' in error and 'drop_null' in error, error

    def test_an_empty_column_list_still_means_every_column(self, client, paste):
        """The half of the rule the refusal above must not swallow: 留空=全部 is what
        the panel says and what saved pipelines do, so a blank list is not a mistake.
        """
        records = [{'a': 1, 'b': None}, {'a': 2, 'b': 3}]
        dataset_id = paste(records, name='blank-columns.csv')
        for columns in ([], '', '   ', ',,,', None):
            body = client.post(
                '/api/analysis/run',
                json={'dataset_id': dataset_id, 'steps': [{'op': 'drop_null', 'params': {'columns': columns}}]},
            ).get_json()
            assert body['row_count'] == 1, (columns, body)

    @pytest.mark.parametrize('junk', ['', '   ', 'abc', None, [], {}, 0, True, 1e400])
    def test_the_pass_through_fields_arrive_untouched(self, app_module, junk):
        """``column`` / ``value`` / ``dtype`` / ``expr`` … have no parser at all, so
        junk is forwarded to pandas verbatim. That is why the operators own the
        "column is not there" answer, not the normalizer.
        """
        out = _normalize('filter_rows', {'column': junk, 'op': junk, 'value': junk})
        assert out == {'column': junk, 'op': junk, 'value': junk, 'keep': 'keep'}
        assert _normalize('convert_type', {'column': junk, 'dtype': junk}) == {
            'column': junk,
            'dtype': junk,
        }

    @pytest.mark.parametrize('junk', ['', '   ', 'abc', None, [], {}, True, 0, 1e400])
    def test_the_defaults_only_apply_to_a_missing_key_not_to_an_empty_one(self, app_module, junk):
        """``params.get('op', 'eq')`` answers ``None`` for a key the browser wrote as
        null, so the fallback to ``eq`` protects a caller that omitted the field
        and not one that cleared it. The operator then refuses the name, which is
        the loud half of this contract.
        """
        out = _normalize('filter_rows', {'column': 'a', 'op': junk})
        assert out['op'] == junk
        out = _normalize('convert_type', {'column': 'a', 'dtype': junk})
        assert out['dtype'] == junk
        # Only an absent key takes the documented default.
        assert _normalize('filter_rows', {'column': 'a'})['op'] == 'eq'
        assert _normalize('convert_type', {'column': 'a'})['dtype'] == 'str'


class TestJunkInTheNumberFields:
    """Numbers arrive as text and must never become a crash or a silent zero.

    ``_optional_int`` / ``_optional_float`` treat blank, unparseable, ``inf`` and
    ``nan`` as "not configured", which is what keeps ``df.sample`` from raising
    and a cleared 行数 from meaning "keep nothing".
    """

    @pytest.mark.parametrize(
        ('raw, expected'),
        [
            ('', None),
            ('   ', None),
            ('abc', None),
            ('1e400', None),
            ('inf', None),
            ('nan', None),
            (None, None),
            ([], None),
            ({}, None),
            (True, None),
            (False, None),
            # The panel can only send text, and ``'0'`` is a real answer there:
            # zero rows. The *number* 0 is falsy and reads as "left empty".
            (0, None),
            ('0', 0),
            ('2.7', 2),
            (-5, -5),
            ('-5', -5),
            ('999999', 999999),
        ],
    )
    def test_the_row_count_is_a_number_or_nothing_at_all(self, app_module, raw, expected):
        out = _normalize('sample_rows', {'n': raw})
        assert out['n'] == expected
        assert out['frac'] is None

    @pytest.mark.parametrize(
        ('raw, expected'),
        [
            ('0.5', 0.5),
            ('2', 2.0),
            ('-1', -1.0),
            ('', None),
            ('abc', None),
            ('1e400', None),
            (None, None),
            (0, None),
            ('0', 0.0),
            (True, None),
            (['a'], None),
        ],
    )
    def test_the_fraction_is_a_number_or_nothing_at_all(self, app_module, raw, expected):
        assert _normalize('sample_rows', {'frac': raw})['frac'] == expected

    def test_a_cleared_number_is_not_a_request_to_empty_the_table(self, app_module, client, paste):
        """``n=''`` normalizes to None, which the service reads as "no bound", so
        the four rows survive. A default of ``0`` here would have emptied every
        form the user opened and never filled.
        """
        dataset_id = paste(CLEAN_TABLE, name='blank-n.csv')
        steps = [{'op': 'sample_rows', 'params': _normalize('sample_rows', {'n': '', 'frac': ''})}]
        body = client.post('/api/analysis/run', json={'dataset_id': dataset_id, 'steps': steps}).get_json()
        assert body['row_count'] == len(CLEAN_TABLE)

    def test_a_negative_row_count_empties_the_table_today(self, app_module, client, paste):
        """CURRENT behaviour, pinned on purpose: nothing clamps 行数 into
        ``_optional_int`` (unlike ``_safe_int``, which takes a minimum), so ``-12``
        reaches ``df.sample`` and answers zero rows — a typo that silently throws
        away the whole crawl instead of refusing it.
        """
        dataset_id = paste(CLEAN_TABLE, name='negative-n.csv')
        params = _normalize('sample_rows', {'n': '-12'})
        assert params['n'] == -12
        body = client.post(
            '/api/analysis/run', json={'dataset_id': dataset_id, 'steps': [{'op': 'sample_rows', 'params': params}]}
        ).get_json()
        assert body['row_count'] == 0

    @pytest.mark.parametrize(
        ('raw, expected'),
        [
            ('4', 4),
            ('1', 1),
            ('0', 'omitted'),
            ('-5', -5),
            ('999999', 999999),
            ('abc', 'omitted'),
            ('', 'omitted'),
            ('   ', 'omitted'),
            ('1e400', 'omitted'),
            ('0, 40, 80', [0.0, 40.0, 80.0]),
            ('0,abc,80', [0.0, 80.0]),
            ('2,2', [2.0, 2.0]),
            ('4,,', 'omitted'),
            (None, 'omitted'),
            ([], 'omitted'),
            (['0', '40'], [0.0, 40.0]),
        ],
    )
    def test_bins_is_a_bucket_count_or_a_list_of_edges(self, app_module, raw, expected):
        """``bins`` is overloaded the way pandas overloads it, and one spelling has
        no answer that does not surprise: ``0``, a blank and an unparseable value
        all *omit* the key, which the service reads as "four buckets" — so a user
        who types 0 gets buckets, not an error.
        """
        out = _normalize('bin_column', {'column': '序号', 'bins': raw})
        if expected == 'omitted':
            assert 'bins' not in out, out
        else:
            assert out['bins'] == expected

    def test_labels_and_edges_are_parsed_independently(self, app_module):
        out = _normalize('bin_column', {'column': 'a', 'bins': '0,1', 'bin_labels': 'lo,,hi'})
        assert out['bins'] == [0.0, 1.0] and out['labels'] == ['lo', 'hi']
        # A label list with nothing in it is not a label list: pandas would then
        # refuse a bucket count that has no matching number of names.
        assert 'labels' not in _normalize('bin_column', {'column': 'a', 'bins': '4', 'bin_labels': ','})


# ─── the twelve filter comparisons, as a node would send them ──────────

# The fields the normalizer transforms; every other field it forwards verbatim.
PARSED_FIELDS = {
    'columns',
    'n',
    'frac',
    'seed',
    'ratios',
    'shard_count',
    'shard_column',
    'shuffle',
    'bins',
    'bin_labels',
    'method',
    'how',
    'ascending',
    'rename_from',
    'rename_to',
    # ``mode`` is a select and ``max_distance`` a count, so both are read and re-shaped
    # rather than forwarded: junk in either becomes the step's own declared default or
    # disappears into the signature default, never the literal the user typed.
    'mode',
    'max_distance',
    # The two model-backed similarity boxes parse their numbers in the normalizer.
    'threshold',
    'top_k',
    # 内容去重's two selects and two switches are re-shaped the same way: a blank select falls
    # back to its declared default and a switch is read by ``as_bool``, never forwarded as the
    # text the browser happened to store.
    'match_mode',
    'keep_mode',
    # 筛选行's 匹配行处理 is the same kind of select: a blank box is the untouched
    # form and keeps the matching rows, so the operator default answers, not ''.
    'filter_keep',
    'ignore_case',
    'swap_tables',
    # Same story for the event-study steps: every one of these carries a declared default,
    # so a blank becomes that default instead of reaching the operator as an empty string.
    'time_new_col',
    'time_part',
    'phase_new_col',
    'phase_edges',
    'phase_labels',
    # Both are omitted when blank rather than defaulted, which makes them re-shaped fields.
    'phase_order_col',
    'evolution_order_col',
    'group_order_col',
    'agg_metrics',
    'n_topics',
    'topic_topn',
    'topic_max_features',
    'topic_method',
    'embedding_model',
    'label_col',
    'index_new_col',
    'label_positive',
    'label_neutral',
    'label_negative',
    # Read and re-shaped like ``label_col``: a blank is omitted rather than forwarded, so
    # the normalizer transforms it.
    'score_col',
    # The phase-proposal numbers all carry a declared default in the step, so a blank or a
    # junk box becomes that default instead of reaching the curve as 0.
    'stages_min_days',
    'stages_max_windows',
    'stages_peak_ratio',
    # The staged model re-reads all five: two fall back to a declared default when blank
    # (``stage_col``, ``word_source``), one is dropped when blank (``stage_order_col``) and two
    # are counted (``stage_topic_counts``, ``topic_sample_n``).
    'stage_col',
    'stage_order_col',
    'stage_topic_counts',
    'topic_sample_n',
    'word_source',
    'topic_lambda',
    # All five label fields are re-shaped: three fall back to a column name when blank, one is
    # a select with a declared default, one is a count.
    'label_words_col',
    'label_samples_col',
    'label_summary_col',
    'label_on_fail',
    'label_max_topics',
    # The cluster summariser re-shapes all six: three fall back to a column name when blank,
    # one is a select with a declared default, two are counts.
    'review_group_col',
    'review_label_col',
    'review_name_col',
    'review_freq_col',
    'review_summary_col',
    'review_on_fail',
    'review_max_groups',
    'review_members',
    'cluster_group_col',
    'cluster_text_col',
    'cluster_summary_col',
    'cluster_on_fail',
    'cluster_max_groups',
    'cluster_sample_n',
    # The lifecycle and flow steps re-shape all six of their fields each: four fall back to a
    # 分阶段 LDA column name when blank, one is dropped when blank (the order column, which is a
    # choice rather than a default) and one is a number.
    'timeline_stage_col',
    'timeline_topic_col',
    'timeline_words_col',
    'timeline_size_col',
    'timeline_order_col',
    'timeline_overlap',
    'flow_stage_col',
    'flow_topic_col',
    'flow_words_col',
    'flow_weights_col',
    'flow_order_col',
    'flow_label_col',
    'flow_min_similarity',
    # The sweep's ends and the co-occurrence counts are all read through ``_optional_int``, so a
    # blank or junk box disappears into the step's default instead of reaching it as ''.
    'coherence_min_topics',
    'coherence_max_topics',
    'coherence_max_documents',
    'cooccur_topn',
    'cooccur_min_count',
    'cooccur_window',
    # The reply graph re-shapes all four: each column falls back to a comment-crawl name when blank.
    'reply_author_col',
    'reply_floor_col',
    'reply_parent_col',
    'reply_article_col',
    # The comparison re-shapes all three: platform and aggregate fall back to a declared default
    # when blank, the value column is forwarded (an empty box means "counts only").
    'compare_platform_col',
    'compare_value_col',
    'compare_agg',
    # Both look-forward steps re-shape every one of their fields: the four column names fall back
    # to what 情感演化曲线 writes (or are dropped, for the two optional alert signals), and every
    # number is read through ``_optional_int`` / ``_optional_float``.
    'forecast_period_col',
    'forecast_value_col',
    'forecast_method',
    'forecast_horizon',
    'forecast_window',
    'forecast_alpha',
    'forecast_beta',
    'forecast_season',
    'forecast_gamma',
    'forecast_min_periods',
    'alert_period_col',
    'alert_index_col',
    'alert_intensity_col',
    'alert_volume_col',
    'alert_streak',
    'alert_swing',
    'alert_heating',
    'alert_volume_floor',
}


class TestTheLabellingStepNeedsTheRunModel:
    """The one analysis step that is not deterministic, and who hands it a model.

    ``topic_label`` asks the model once per topic row. The client comes from the process node's
    own builder, so these tests pin the WIRING — that a run without a model is refused before
    any question is paid for, that a non-LLM step never builds one, and that the API door
    (which has no run context at all) answers with a named refusal instead of an empty column.
    """

    TOPICS = [
        {'stage': '发酵期', 'topic': 'TopicⅠ-1', 'feature_words': '谣言、暴力、捞', 'sample_texts': '原文甲'},
        {'stage': '爆发期', 'topic': 'TopicⅡ-1', 'feature_words': '性别、对立、煽动', 'sample_texts': '原文乙'},
    ]

    class _Client:
        label = 'ollama:stub'

        def __init__(self):
            self.prompts = []

        def chat(self, prompt, max_retries=2, on_delta=None):
            self.prompts.append(prompt)
            return '概括：网络暴力的谩骂'

    def _node(self, operation='topic_label', **params):
        return {'id': 'node-9', 'type': 'analysis', 'operation': operation, 'params': dict(params)}

    def test_the_api_door_refuses_because_it_has_no_model_to_give(self, client, app_module, paste):
        from i18n import t

        dataset_id = paste(self.TOPICS, name='topics-for-label.csv')
        response = client.post(
            '/api/analysis/run',
            json={
                'dataset_id': dataset_id,
                'steps': [{'op': 'topic_label', 'params': {'words_col': 'feature_words', 'summary_col': '概括'}}],
            },
        )
        assert response.status_code == 400
        assert t('analysis.api_needs_workflow', ops='topic_label') == response.get_json()['error']

    def test_a_run_without_a_model_is_refused_before_the_first_call(self, app_module, monkeypatch):
        from services.analysis.pipeline import UnknownOperationError

        calls = []
        monkeypatch.setattr(
            _analysis_plugin(), 'build_llm_run_ctx', lambda *a, **k: calls.append(a) or {'client': None}
        )
        monkeypatch.setitem(app_module.execution_state, 'llm', {})
        with pytest.raises(UnknownOperationError, match='模型'):
            _analysis_plugin().execute_analysis_node(self._node(), list(self.TOPICS))
        assert calls == [], 'the refusal is issued before a client is even built'

    def test_a_node_model_override_counts_as_a_configured_model(self, app_module, monkeypatch):
        client = self._Client()
        seen = {}

        def fake_ctx(node, op, ctx=None):
            seen['op'] = op
            return {'client': client, 'cancel_event': None}

        monkeypatch.setattr(_analysis_plugin(), 'build_llm_run_ctx', fake_ctx)
        monkeypatch.setitem(app_module.execution_state, 'llm', {'provider': 'ollama', 'model': ''})
        rows = _analysis_plugin().execute_analysis_node(self._node(model='qwen3'), list(self.TOPICS))
        assert seen == {'op': 'topic_label'}, 'the step names itself so the client is built for it'
        assert [row['主题概括'] for row in rows] == ['网络暴力的谩骂'] * 2
        assert len(client.prompts) == 2

    def test_a_deterministic_step_never_builds_a_client(self, app_module, monkeypatch):
        def boom(*_args, **_kwargs):
            raise AssertionError('a step that needs no model must not ask for one')

        monkeypatch.setattr(_analysis_plugin(), 'build_llm_run_ctx', boom)
        rows = _analysis_plugin().execute_analysis_node(
            self._node('select_columns', columns='stage, topic'), list(self.TOPICS)
        )
        assert set(rows[0]) == {'stage', 'topic'}

    def test_the_review_step_names_itself_to_the_client_builder(self, app_module, monkeypatch):
        """``_llm_run_ctx`` reads the operation to size the answer, and the run console prints it.
        A hardcoded ``'topic_label'`` used to mean a cluster review was logged — and capped — as
        if it were a topic summary."""
        clusters = [
            {'聚类': 0, '聚类标签': '数字治理', '节点': '数字政府', '频次': 12},
            {'聚类': 0, '聚类标签': '数字治理', '节点': '政务服务', '频次': 7},
            {'聚类': 1, '聚类标签': '乡村振兴', '节点': '乡村治理', '频次': 9},
        ]
        client = self._Client()
        seen = {}

        def fake_ctx(node, op, ctx=None):
            seen['op'] = op
            return {'client': client, 'cancel_event': None}

        monkeypatch.setattr(_analysis_plugin(), 'build_llm_run_ctx', fake_ctx)
        monkeypatch.setitem(app_module.execution_state, 'llm', {'provider': 'ollama', 'model': 'qwen3'})
        rows = _analysis_plugin().execute_analysis_node(self._node('cluster_review'), clusters)
        assert seen == {'op': 'cluster_review'}
        assert len(rows) == 2, 'one review row per cluster'
        assert len(client.prompts) == 2
        assert 'LLR 标签：数字治理' in client.prompts[0]


class TestJunkAcrossEveryField:
    """The whole field vocabulary of the panel, fed the whole junk vocabulary.

    The normalizer runs inside a request handler and inside a node executor, so a
    ``TypeError`` raised here is an HTTP 500 or an opaque node failure — the two
    outcomes this repo keeps converting into a named refusal. Nothing it does to
    a value may depend on the value's type.
    """

    @pytest.mark.parametrize('op', [op for op in sorted(_registry()) if op != 'rename_columns'])
    def test_no_field_and_no_value_can_make_the_normalizer_raise(self, app_module, op):
        """Thirteen of the fourteen branches judge nothing on the way: any value
        the panel can write, however wrong, comes out as kwargs.
        ``rename_columns`` is the exception and is pinned by its own test below,
        because it uses an incoming value as a dict key and can raise.
        """
        fields = sorted(_panel_fields(op))
        assert fields, op
        for field in fields:
            for junk in JUNK:
                payload = {key: PANEL_VALUE[key] for key in fields}
                payload[field] = junk
                assert isinstance(_normalize(op, payload), dict), (op, field, junk)

    @pytest.mark.parametrize('op', sorted(_registry()))
    def test_a_word_field_reaches_the_operator_untouched(self, app_module, op):
        """A word field is the operator's business, not the normalizer's: the
        service owns "this column does not exist" and "this operator name is not a
        name", and it can only do that if the value arrives as written.
        """
        for field in sorted(_panel_fields(op) - PARSED_FIELDS):
            for junk in ['', 'abc', 999999, None, [], {'k': 1}, True]:
                payload = {key: PANEL_VALUE[key] for key in _panel_fields(op)}
                payload[field] = junk
                out = _normalize(op, payload)
                assert junk in out.values(), (op, field, out)


# ─── the twelve filter comparisons, as a node would send them ──────────

# A table with one real integer column, one text column whose values look like
# numbers, an empty cell, a None and a duplicate row.
FILTER_TABLE = [
    {'名称': '甲', '序号': 3, '城市': '北京'},
    {'名称': '乙', '序号': 5, '城市': ''},
    {'名称': '丙', '序号': 1, '城市': '上海'},
    {'名称': '丁', '序号': 4, '城市': '北京'},
    {'名称': '戊', '序号': None, '城市': '广州'},
]

FILTER_SWEEP = {
    # case name -> (column, op, value, rows left), measured on FILTER_TABLE
    # The four literal comparisons are measured AFTER the fix that made them agree with each
    # other: the panel's 值 box is text, and ``eq``/``in`` compared it against an integer
    # column, so 序号 等于 3 answered no rows while 序号 大于 3 answered some. A filter the
    # user could see matching in the preview came back empty and settled DONE, starving every
    # node below it.
    'number_eq': ('序号', 'eq', '3', 1),
    'number_ne': ('序号', 'ne', '3', 4),
    'number_gt': ('序号', 'gt', '3', 2),
    'number_gte': ('序号', 'gte', '3', 3),
    'number_lt': ('序号', 'lt', '3', 1),
    'number_lte': ('序号', 'lte', '3', 2),
    'number_contains': ('序号', 'contains', '3', 1),
    'number_not_contains': ('序号', 'not_contains', '3', 4),
    'number_in': ('序号', 'in', '3, 5', 2),
    'number_not_in': ('序号', 'not_in', '3, 5', 3),
    'number_is_null': ('序号', 'is_null', '', 1),
    'number_not_null': ('序号', 'not_null', '', 4),
    'text_eq': ('城市', 'eq', '北京', 2),
    'text_ne': ('城市', 'ne', '北京', 3),
    'text_gt': ('城市', 'gt', '3', 0),
    'text_in': ('城市', 'in', '北京,上海', 3),
    'text_not_in': ('城市', 'not_in', '北京', 3),
    'text_contains': ('城市', 'contains', '京', 2),
    'text_not_contains': ('城市', 'not_contains', '京', 3),
    'text_is_null': ('城市', 'is_null', '', 1),
    'text_not_null': ('城市', 'not_null', '', 4),
    'row_eq': ('名称', 'eq', '丙', 1),
    'row_not_in': ('名称', 'not_in', '甲,乙,丙', 2),
}


def _step(op: str, params: dict) -> list:
    return [{'op': op, 'params': params}]


def _run_analysis_chain(client, app_module, paste, operation, params, records=None, steps=None):
    """``upload → 分析 node``, answered with the node's own status and stored rows.

    A real run, because the boundary under test is the node's own: the panel's
    flat fields go into ``params``, the executor normalizes them, and what comes
    back is what a user sees in the preview. ``operation`` travels inside
    ``params`` exactly as ``updateParam`` writes it. ``steps=`` takes the other
    door — the node's step list, which no normalizer ever touches.

    The status is returned as well as the rows, because half of this file's
    contract is a node that must NOT settle done: a step this table cannot carry
    out has to fail with its reason, and asserting only "no rows" would also be
    satisfied by an operation that legitimately found nothing to keep.
    """
    from run_wait import run_finished

    from services.analysis.pipeline import DataAnalysisService

    body = records or FILTER_TABLE
    dataset_id = paste(body, name='analysis-node.csv')
    node_params = {'steps': steps} if steps is not None else {'operation': operation, **params}
    chain = [
        {
            'id': 'node-1',
            'type': 'upload',
            'title': 'upload',
            'params': {'dataset_id': dataset_id, 'row_count': len(body)},
        },
        {'id': 'node-target', 'type': 'analysis', 'title': 'analysis', 'params': node_params},
    ]
    connections = [{'from': 'node-1', 'to': 'node-target'}]
    started = client.post(
        '/api/workflow/execute',
        json={
            'workflow': {'nodes': chain, 'connections': connections, 'settings': {'mode': 'serial'}},
            'workflow_name': 'analysis-api',
        },
    )
    assert started.status_code == 200, started.get_json()
    assert run_finished(app_module), 'the run never settled'
    run_id = started.get_json()['run_id']
    status = app_module._RUN_STORE.node_statuses(run_id).get('node-target', {})
    rows = app_module._RUN_STORE.load_rows(run_id, 'node-target')
    # The node ran the operation the registry knows, not a look-alike.
    assert operation == '' or operation in DataAnalysisService._operations()
    return status, rows


def _run_analysis_node(client, app_module, paste, operation, params, records=None, steps=None):
    """The same chain, for the cases that expect the node to succeed."""
    status, rows = _run_analysis_chain(client, app_module, paste, operation, params, records=records, steps=steps)
    assert status.get('status') == 'done', status.get('error') or status
    return rows


class TestFilterOperatorsThroughTheApi:
    """Every comparison name the panel offers, through the node's own kwargs.

    The service half is swept in ``tests/unit/analysis/test_data_analysis.py``; what this
    class owns is the whole path a 过滤 rows node takes — flat form fields in,
    normalization, ``run_pipeline``, HTTP answer out — including the four names
    (``not_in``, ``gt``, ``lt``, ``lte``) no node-level case had ever sent, and a
    column the table does not have.
    """

    @pytest.mark.parametrize('case', sorted(FILTER_SWEEP))
    def test_the_measured_row_count_for_each_comparison(self, app_module, client, paste, case):
        column, op, value, expected = FILTER_SWEEP[case]
        dataset_id = paste(FILTER_TABLE, name=f'filter-{case}.csv')
        params = _normalize('filter_rows', {'column': column, 'op': op, 'value': value})
        body = client.post(
            '/api/analysis/run', json={'dataset_id': dataset_id, 'steps': _step('filter_rows', params)}
        ).get_json()
        assert body['row_count'] == expected, (case, params, body['preview'])

    def test_deleting_the_matching_rows_is_reachable_from_the_panel_box(self, app_module, client, paste):
        """The 匹配行处理 box: the same condition, read as the complement.

        This is the request "某一行有这个值就删掉这一行" sent the way the node's own form
        sends it — the flat ``filter_keep`` field through ``_normalize_analysis_params``.
        """
        dataset_id = paste(FILTER_TABLE, name='filter-drop.csv')
        params = _normalize('filter_rows', {'column': '城市', 'op': 'eq', 'value': '北京', 'filter_keep': 'exclude'})
        body = client.post('/api/analysis/run', json={'dataset_id': dataset_id, 'steps': _step('filter_rows', params)})
        result = body.get_json()
        assert result['ok'], result
        assert result['row_count'] == 3, result['preview']
        assert [row['城市'] for row in result['preview']] == ['', '上海', '广州']

    def test_a_column_that_is_not_in_the_table_is_refused_for_every_operator(self, app_module, client, paste):
        """For every one of the twelve names: a filter cannot decide anything about a
        column this table does not have, and passing the rows through untouched used to
        settle the node DONE — so an export shipped *unfiltered* data under a green
        check, and a rename earlier in the pipeline turned a filter into a silent
        pass-through. Refusing names the column instead.
        """
        dataset_id = paste(FILTER_TABLE, name='filter-ghost.csv')
        for op in sorted({row[1] for row in FILTER_SWEEP.values()}):
            params = _normalize('filter_rows', {'column': '不存在', 'op': op, 'value': 'x'})
            response = client.post(
                '/api/analysis/run', json={'dataset_id': dataset_id, 'steps': _step('filter_rows', params)}
            )
            assert response.status_code == 400, (op, response.get_json())
            error = response.get_json()['error']
            assert '不存在' in error and 'filter_rows' in error, (op, error)

    @pytest.mark.parametrize('op', ['gt', 'gte', 'lt', 'lte'])
    @pytest.mark.parametrize('value', ['', '   ', 'abc', None, '3, 5'])
    def test_a_comparison_without_a_number_is_a_400_naming_the_bound(self, app_module, client, paste, op, value):
        """The value the user left blank is the same shape as the one they mistyped,
        and both refuse: ``float('')`` never reaches pandas, and the message quotes
        what arrived.
        """
        dataset_id = paste(FILTER_TABLE, name='filter-bound.csv')
        params = _normalize('filter_rows', {'column': '序号', 'op': op, 'value': value})
        body = {'dataset_id': dataset_id, 'steps': _step('filter_rows', params)}
        response = client.post('/api/analysis/run', json=body)
        assert response.status_code == 400
        message = response.get_json()['error']
        assert 'needs a numeric value' in message and repr(value) in message

    def test_an_operator_the_service_does_not_know_is_refused_by_name(self, app_module, client, paste):
        """The normalizer forwards an unrecognised name untouched (it owns no
        opinion), so the refusal has to come from somewhere down the line — for every
        one of the twelve names, each asked for with a suffix that makes it unknown. A
        fallback to ``eq`` here would answer a mistyped filter with "the data was
        already clean", which is the failure this repo refuses to print.

        The gate in ``run_pipeline`` answers first now, so the sentence is the
        catalogued one and lists the names the parameter does accept; the operator's own
        refusal stays as the second line of defence for a direct caller.
        """
        dataset_id = paste(FILTER_TABLE, name='filter-unknown.csv')
        for op in sorted({row[1] for row in FILTER_SWEEP.values()}):
            unknown = f'{op}_nope'
            params = _normalize('filter_rows', {'column': '城市', 'op': unknown, 'value': '北京'})
            response = client.post(
                '/api/analysis/run', json={'dataset_id': dataset_id, 'steps': _step('filter_rows', params)}
            )
            assert response.status_code == 400, (op, response.get_json())
            error = response.get_json()['error']
            assert unknown in error, (op, error)
            assert 'eq' in error, f'{op} was refused without naming what it accepts: {error}'


# ─── two traps read out of the source ──────────────────────────────────


@pytest.mark.serial
class TestStepEnumsRefusedByName:
    """Every select-shaped parameter of a cleaning step, on the list or refused by name.

    The four spellings a step used to accept for one meaning are the point: an unknown
    ``convert_type`` dtype produced **text** (the ``else`` branch of a chain that never
    said so), an unknown ``fill_null`` method produced a literal fill (so
    ``method='mean'`` wrote the word 'mean' into every empty cell), and an unknown
    ``drop_null`` ``how`` died inside pandas with a stack trace no console line could
    attribute. ``/api/analysis/run`` and the analysis node both pass the same gate.
    """

    @pytest.mark.parametrize(
        ('op', 'key', 'allowed'),
        [
            ('drop_null', 'how', ['any', 'all']),
            ('fill_null', 'method', ['ffill', 'pad', 'bfill', 'backfill']),
            ('convert_type', 'dtype', ['str', 'int', 'float', 'bool', 'datetime']),
            ('join_tables', 'how', ['left', 'right', 'inner', 'outer', 'cross']),
            (
                'filter_rows',
                'op',
                [
                    'eq',
                    'ne',
                    'gt',
                    'gte',
                    'lt',
                    'lte',
                    'contains',
                    'not_contains',
                    'in',
                    'not_in',
                    'is_null',
                    'not_null',
                ],
            ),
            ('filter_rows', 'keep', ['keep', 'exclude']),
        ],
    )
    def test_every_name_the_step_accepts_still_reaches_the_step(self, client, paste, op, key, allowed):
        """The refusal must not have cost a step any of its real answers.

        Sent as a step list, not through the normalizer: the gate is what decides here,
        and ``_normalize_analysis_params`` owns only the shape of a value (pinned by
        :class:`TestNormalizedKwargs`). ``join_tables`` still needs a right-hand table no
        HTTP caller can supply, so reaching *that* complaint is the proof its ``how`` was
        accepted.
        """
        dataset_id = paste(CLEAN_TABLE, name=f'enum-{op}-{key}.csv')
        extra = {
            'drop_null': {'columns': ['名称']},
            'fill_null': {'columns': ['名称'], 'value': 'x'},
            'convert_type': {'column': '名称'},
            'join_tables': {'left_on': '名称', 'right_on': '名称'},
            # A numeric column: four of the twelve names compare with float(), so a
            # text column would answer 400 for a reason that is not this test's subject.
            'filter_rows': {'column': '序号', 'op': 'eq', 'value': '3'},
        }[op]
        for name in allowed:
            response = client.post(
                '/api/analysis/run', json={'dataset_id': dataset_id, 'steps': _step(op, {**extra, key: name})}
            )
            error = (response.get_json() or {}).get('error', '')
            assert response.status_code == 200 or 'other_df' in error, (op, key, name, response.status_code, error)

    @pytest.mark.parametrize(
        ('op', 'key', 'wrong'),
        [
            ('drop_null', 'how', 'both'),
            ('drop_null', 'how', 'Any'),
            ('fill_null', 'method', 'mean'),
            ('convert_type', 'dtype', 'number'),
            ('convert_type', 'dtype', 'Int64'),
            ('join_tables', 'how', 'full'),
            ('filter_rows', 'keep', 'both'),
        ],
    )
    def test_a_name_the_step_does_not_have_is_answered_with_the_list_it_does(self, client, paste, op, key, wrong):
        """Case is not folded here: ``'Any'`` and ``'Int64'`` are names this step does not
        have, and guessing them into ``any``/``int`` is the same silent substitution one
        spelling shorter down would have to guess too.
        """
        dataset_id = paste(CLEAN_TABLE, name=f'enum-bad-{op}.csv')
        extra = {
            'drop_null': {'columns': ['名称']},
            'fill_null': {'columns': ['名称'], 'value': 'x'},
            'convert_type': {'column': '名称'},
            'join_tables': {'left_on': '名称', 'right_on': '名称'},
            'filter_rows': {'column': '名称', 'value': 'x'},
        }[op]
        response = client.post(
            '/api/analysis/run', json={'dataset_id': dataset_id, 'steps': _step(op, {**extra, key: wrong})}
        )
        assert response.status_code == 400, response.get_json()
        error = response.get_json()['error']
        assert wrong in error and key in error and op in error, error

    def test_a_padded_option_is_the_option_it_spells(self, client, paste):
        """Stripping happens before the check *and* before the operation, so a name that
        passes is a name that runs — a gate that forgave padding the operator would still
        choke on is a gate that lies.
        """
        dataset_id = paste(CLEAN_TABLE, name='enum-padded.csv')
        body = client.post(
            '/api/analysis/run',
            json={'dataset_id': dataset_id, 'steps': _step('drop_null', {'columns': [' 名称 '], 'how': '  all  '})},
        ).get_json()
        # 全部为空 on this table: no row has every column empty, so nothing is dropped —
        # which is also the proof the padded subset resolved instead of widening.
        assert body['row_count'] == len(CLEAN_TABLE), body
        assert body['report'][0]['params'] == {'columns': ['名称'], 'how': 'all'}, body['report']

    def test_a_blank_option_is_the_step_s_own_default_and_is_not_refused(self, client, paste):
        """Deleting the text in a dropdown is not a wrong answer; it is no answer, and the
        step's declared default is what the panel showed.
        """
        dataset_id = paste(CLEAN_TABLE, name='enum-blank.csv')
        for op, extra, key in (
            ('drop_null', {'columns': ['名称']}, 'how'),
            ('fill_null', {'columns': ['名称'], 'value': 'x'}, 'method'),
            ('convert_type', {'column': '名称'}, 'dtype'),
        ):
            for blank in ('', '   ', None):
                response = client.post(
                    '/api/analysis/run', json={'dataset_id': dataset_id, 'steps': _step(op, {**extra, key: blank})}
                )
                assert response.status_code == 200, (op, blank, response.get_json())


@pytest.mark.serial
class TestABooleanAndATextMeanTheSameThing:
    """``ascending`` is a switch, and a switch has two spellings on disk.

    The browser's checkbox writes the strings ``'true'``/``'false'``; a workflow file,
    an API caller or any later serialization writes a real JSON boolean. The normalizer
    used to compare against one of the two (``params.get('ascending', 'true') ==
    'true'``), which read the *other* one as "descending" — the direction the user chose
    inverted, silently, and the run still settled done. Both readings are now
    ``core.refs.as_bool``, which knows the two grammars, both interface languages,
    case and padding, and answers the declared default for a value that states nothing.

    ``_to_bool`` in this package is NOT the same helper: it is the reading of a
    *scraped cell*, where anything not falsey is on. Applied to a parameter it would
    turn a cleared box into "descending", which is the opposite of the figure the panel
    shows in that box.
    """

    @pytest.mark.parametrize(
        ('sent, ascending'),
        [
            ('true', True),
            ('false', False),
            ('True', True),
            ('TRUE', True),
            (' true ', True),
            (True, True),
            (False, False),
            (1, True),
            (0, False),
            ('yes', True),
            ('off', False),
            # A value that is neither spelling answers the declared default (ascending).
            ('', True),
            (None, True),
            ('abc', True),
            (['true'], True),
        ],
    )
    def test_either_grammar_selects_the_same_direction(self, app_module, sent, ascending):
        out = _normalize('sort_rows', {'column': '序号', 'ascending': sent})
        assert out['ascending'] is ascending, sent
        # An absent field is the documented default, the only other way up.
        assert _normalize('sort_rows', {'column': '序号'})['ascending'] is True

    def test_a_boolean_true_sorts_the_table_up(self, client, app_module, paste):
        """The end-to-end half of the grid, from the workflow file a caller writes:
        the boolean used to come back in the opposite order to the one the box claims.
        """
        rows = _run_analysis_node(client, app_module, paste, 'sort_rows', {'column': '序号', 'ascending': True})
        assert [row['序号'] for row in rows][:4] == [1, 3, 4, 5]

    def test_the_word_true_sorts_it_the_same_way(self, client, app_module, paste):
        boolean = _run_analysis_node(client, app_module, paste, 'sort_rows', {'column': '序号', 'ascending': True})
        text = _run_analysis_node(client, app_module, paste, 'sort_rows', {'column': '序号', 'ascending': 'true'})
        assert [row['序号'] for row in boolean] == [row['序号'] for row in text]

    def test_a_cleared_box_is_the_default_direction(self, client, app_module, paste):
        """Deleting what was in the box is not the same click as unticking it: the
        stored text becomes ``''``, which states nothing, and 升序 stays checked in the
        panel. The old comparison answered that with a descending table.
        """
        cleared = _run_analysis_node(client, app_module, paste, 'sort_rows', {'column': '序号', 'ascending': ''})
        assert [row['序号'] for row in cleared][:4] == [1, 3, 4, 5]


@pytest.mark.serial
class TestRenameWithoutANewName:
    """``mapping[from] = params.get('rename_to', '')`` — an empty target is a name.

    The panel shows two boxes; filling only the first is a half-finished thought,
    and the node renames the column to the empty string. Every later reader of that
    table — the preview, the chart's field dropdown, the export header — then looks
    at a column called ``""`` (or at nothing, because a blank key is what the
    browser uses for "no column chosen"). Refusing the step, or leaving the column
    alone, are the two answers a user can act on; neither is what happens. Pinned
    as CURRENT behaviour.
    """

    def test_the_mapping_is_built_with_an_empty_target(self, app_module):
        assert _normalize('rename_columns', {'rename_from': '城市'}) == {'mapping': {'城市': ''}}
        assert _normalize('rename_columns', {'rename_from': '城市', 'rename_to': ''}) == {'mapping': {'城市': ''}}

    @pytest.mark.parametrize('rename_from', [['a', 'b'], {'k': 1}])
    def test_an_unhashable_source_name_raises_inside_the_normalizer(self, app_module, rename_from):
        """CURRENT behaviour, pinned because it is the one branch that can break a
        run rather than disappoint it: ``mapping[params['rename_from']] = …`` uses
        the incoming value as a dict key, so a JSON list or object — which the
        panel cannot send but a workflow file can — dies with
        ``TypeError: unhashable type`` inside the node executor. Every other
        branch normalizes junk into *kwargs* and lets the operator refuse by name.
        """
        with pytest.raises(TypeError) as excinfo:
            _normalize('rename_columns', {'rename_from': rename_from, 'rename_to': '新'})
        assert 'unhashable type' in str(excinfo.value)

    def test_a_rename_without_a_new_name_fails_the_node(self, client, app_module, paste):
        """The panel shows two boxes; filling only the first is a half-finished thought.

        It used to rename the column to the empty string and settle DONE, so every
        later reader of that table — the preview, the chart's field dropdown, the export
        header — looked at a column called ``""`` (or at nothing, because a blank key is
        what the browser uses for "no column chosen"). Now the step is refused and the
        column keeps its name.
        """
        status, rows = _run_analysis_chain(client, app_module, paste, 'rename_columns', {'rename_from': '城市'})
        assert status.get('status') == 'failed', status
        error = status.get('error') or ''
        assert '城市' in error and 'rename' in error, error
        assert rows == [], 'a refused step must not hand out a table with a nameless column'

    def test_a_rename_naming_no_such_column_fails_the_node(self, client, app_module, paste):
        status, rows = _run_analysis_chain(
            client, app_module, paste, 'rename_columns', {'rename_from': 'nope', 'rename_to': '新'}
        )
        assert status.get('status') == 'failed', status
        assert 'nope' in (status.get('error') or '')
        assert rows == []

    def test_a_rename_onto_an_existing_column_is_refused_not_silently_truncated(self, client, app_module, paste):
        """``题名 → 标题`` on a table that already has 标题 produced two 标题 columns; the node
        boundary (``to_dict('records')``) then kept ONE of them with a pandas warning, so the
        renamed values vanished and the reader got the old column under the new name."""
        frame = [{'题名': 'A', '标题': '旧1'}, {'题名': 'B', '标题': '旧2'}]
        status, rows = _run_analysis_chain(
            client,
            app_module,
            paste,
            '',
            {},
            records=frame,
            steps=_step('rename_columns', {'mapping': {'题名': '标题'}}),
        )
        assert status.get('status') == 'failed', status
        assert '标题' in (status.get('error') or ''), status
        assert rows == [], 'a refused step must not hand out a table with two same-named columns'

    def test_a_rename_that_names_both_columns_renames_it(self, client, app_module, paste):
        """The refusal is about the missing half, not about renaming.

        ``FILTER_TABLE`` has no 城市 column, so the pair this file's own fixtures do
        have is the one that has to keep working.
        """
        rows = _run_analysis_node(
            client,
            app_module,
            paste,
            'rename_columns',
            {'rename_from': '名称', 'rename_to': 'renamed'},
            records=[{'名称': 'a', 'n': 1}, {'名称': 'b', 'n': 2}],
        )
        assert {'renamed' in row for row in rows} == {True}, rows
        assert '名称' not in rows[0], rows

    @pytest.mark.parametrize(
        ('rename_from, mapping'),
        [
            ('城市', {'城市': '新'}),
            # The guard is ``if params.get('rename_from')`` — truthiness, so the
            # falsy spellings build no mapping at all…
            ('', {}),
            (0, {}),
            (None, {}),
            (False, {}),
            ([], {}),
            # …and everything else names a column, whether or not it exists. A
            # whitespace name renames nothing and reports success; so does a typo.
            ('   ', {'   ': '新'}),
            ('nope', {'nope': '新'}),
            (123, {123: '新'}),
        ],
    )
    def test_only_a_falsy_source_names_nothing(self, app_module, rename_from, mapping):
        assert _normalize('rename_columns', {'rename_from': rename_from, 'rename_to': '新'}) == {'mapping': mapping}


# ─── the two ways a step list reaches the operators ────────────────────


@pytest.mark.serial
class TestBothStepPathsReadTheSameParameters:
    """A step list and a flat single-operation node now mean the same thing.

    ``_normalize_analysis_params`` used to be called from exactly one place: the branch
    that turns a node's *flat* settings into one step. A node carrying a step list (the
    shape ``/api/analysis/run`` accepts, and the shape a workflow file can hold) sent its
    params straight to ``run_pipeline`` as kwargs, so ``columns: '名称, 城市'`` was not a
    list of two names but an iterable of seven characters — a step that quietly did
    nothing, invisible from a UI whose two forms look identical. The reading moved into
    ``run_pipeline``, which both doors pass through, so this class pins the equality
    that the asymmetry used to break.
    """

    def test_a_panel_shaped_step_now_selects_the_columns_it_names(self, client, paste):
        dataset_id = paste(FILTER_TABLE, name='raw-steps.csv')
        steps = [{'op': 'select_columns', 'params': {'columns': '名称, 城市'}}]
        body = client.post('/api/analysis/run', json={'dataset_id': dataset_id, 'steps': steps}).get_json()
        assert set(body['preview'][0]) == {'名称', '城市'}, body['preview']
        assert body['report'][0]['params'] == {'columns': ['名称', '城市']}, body['report']

    def test_the_same_words_as_a_single_operation_select_two_columns(self, client, app_module, paste):
        """The two spellings of one intent, side by side."""
        dataset_id = paste(FILTER_TABLE, name='normalized-step.csv')
        params = _normalize('select_columns', {'columns': '名称, 城市'})
        body = client.post(
            '/api/analysis/run', json={'dataset_id': dataset_id, 'steps': _step('select_columns', params)}
        ).get_json()
        assert set(body['preview'][0]) == {'名称', '城市'}

    def test_a_node_with_a_step_list_is_the_same_path(self, client, app_module, paste):
        """Both node doors — ``steps`` and the flat form — answer the same table."""
        raw = _run_analysis_node(
            client, app_module, paste, '', {}, steps=[{'op': 'select_columns', 'params': {'columns': '名称, 城市'}}]
        )
        normalized = _run_analysis_node(client, app_module, paste, 'select_columns', {'columns': '名称, 城市'})
        assert [set(row) for row in raw] == [set(row) for row in normalized]
        assert set(raw[0]) == {'名称', '城市'}

    def test_a_padded_column_name_still_resolves(self, client, paste):
        """Padding comes off a name, the way ``Field.value_from`` takes it off a crawl
        field: ``' 名称 '`` is the same column, not a typo to be dropped.
        """
        dataset_id = paste(FILTER_TABLE, name='padded-steps.csv')
        body = client.post(
            '/api/analysis/run',
            json={'dataset_id': dataset_id, 'steps': [{'op': 'select_columns', 'params': {'columns': [' 名称 ']}}]},
        ).get_json()
        assert set(body['preview'][0]) == {'名称'}, body['preview']


# ─── the panel/normalizer field contract ───────────────────────────────

# One plausible value per field the browser can write, chosen so that the value
# differs from the field's own default: a field whose probe equals the default is
# indistinguishable from a field the normalizer ignores.
PANEL_VALUE = {
    'columns': 'a, b',
    'column': 'a',
    'model': 'BAAI/bge-small-zh-v1.5',
    'threshold': '0.9',
    'query': '好',
    'top_k': '3',
    'value': 'x',
    'op': 'contains',
    'how': 'all',
    'method': 'ffill',
    'rename_from': 'a',
    'rename_to': 'b',
    'dtype': 'int',
    'ascending': 'false',
    'n': '3',
    'frac': '0.5',
    'seed': '7',
    'row_col': 'a',
    'col_col': 'b',
    'ratios': '0.6,0.4',
    'shard_count': '3',
    'shard_column': 'P',
    'shuffle': 'true',
    'group_col': 'a',
    'agg_col': 'b',
    'agg_func': 'mean',
    # Omitted when blank, so the probe has to be a name to show the box is read at all.
    'group_order_col': 'r',
    'agg_metrics': '值:mean',
    'join_how': 'inner',
    'left_on': 'a',
    'right_on': 'b',
    'keep_mode': 'keep',
    # The single-table filter's own direction box: ``keep`` is anti_join's key on the
    # same form, so the panel names this one ``filter_keep``.
    'filter_keep': 'exclude',
    'match_mode': 'text',
    'ignore_case': 'true',
    'swap_tables': 'true',
    'new_col': 'c',
    'expr': 'a + 1',
    'bin_new_col': 'd',
    'bins': '0, 1, 2',
    'bin_labels': 'lo, hi',
    'mode': 'normalized',
    'max_distance': '2',
    'time_new_col': '天',
    # Deliberately NOT the declared default ('date'/'阶段'): a probe that equals the
    # default cannot prove the field is read at all, because dropping it produces the
    # same kwargs.
    'time_part': 'month',
    'phase_new_col': '期',
    'phase_edges': '2024-05-01, 2024-05-08',
    'phase_labels': '前, 后',
    # Both order columns are read "blank = the feature is off", so the probe has to be a name:
    # the only way to show the box reaches the operator at all.
    'phase_order_col': '序号',
    'evolution_order_col': '序号',
    'n_topics': '3',
    'topic_topn': '4',
    'topic_max_features': '500',
    'topic_method': 'lda',
    'embedding_model': 'some/model',
    # The staged model's own fields. ``stage_col`` is not the default it falls back to, and
    # ``word_source`` is not the default a blank select would answer with.
    'stage_col': '期',
    'stage_order_col': '日期',
    'stage_topic_counts': '2, 3',
    'topic_sample_n': '2',
    'word_source': 'lda',
    # λ is a float, and 0 is a real answer: the probe is 0.5 so that both a dropped field and
    # an ``or``-style default would show up as a changed kwargs set.
    'topic_lambda': '0.5',
    # The labelling step's boxes. None of them is the value an untouched form falls back to,
    # which is the only way to show the normalizer read the box at all.
    'label_words_col': '词',
    'label_samples_col': '样本',
    'label_summary_col': '概括',
    'label_on_fail': 'blank',
    'label_max_topics': '5',
    'review_group_col': '簇号',
    'review_label_col': '簇标签',
    'review_name_col': '术语',
    'review_freq_col': '词频',
    'review_summary_col': '前沿',
    'review_on_fail': 'blank',
    'review_max_groups': '4',
    'review_members': '5',
    'cluster_group_col': '簇',
    'cluster_text_col': '内容',
    'cluster_summary_col': '概述',
    'cluster_on_fail': 'blank',
    'cluster_max_groups': '3',
    'cluster_sample_n': '2',
    # None of these is the step's own default, for the same reason as time_part above.
    'stages_min_days': '4',
    'stages_max_windows': '3',
    'stages_peak_ratio': '3',
    'label_col': 'emotion',
    'index_new_col': 'idx',
    'label_positive': 'Joy',
    'label_neutral': 'Neutral',
    'label_negative': 'Anger',
    # Blank means "no intensity line", so the probe is a name: the only way to tell that
    # the field reaches the kwargs at all.
    'score_col': 'score',
    # The lifecycle and flow steps name the columns 分阶段 LDA writes. Every probe is a DIFFERENT
    # name from the fallback the branch applies when the box is blank, which is what proves the
    # box was read rather than ignored.
    'timeline_stage_col': '期',
    'timeline_topic_col': '主题',
    'timeline_words_col': '词',
    'timeline_size_col': '行数',
    'timeline_order_col': '日期',
    'timeline_overlap': '0.7',
    'flow_stage_col': '期',
    'flow_topic_col': '主题',
    'flow_words_col': '词',
    'flow_weights_col': '权重',
    'flow_order_col': '日期',
    # Blank means the sankey keeps drawing bare row labels, so the probe has to be a name.
    'flow_label_col': '主题概括',
    'flow_min_similarity': '0.6',
    # The sweep's two ends and its sample cap: none of the three is the step's own default.
    'coherence_min_topics': '3',
    'coherence_max_topics': '6',
    'coherence_max_documents': '50',
    # ``cooccur_window`` is probed at 5 rather than 0 because 0 is what an empty box means, and
    # a probe equal to the default cannot show that the field was read at all.
    'cooccur_topn': '12',
    'cooccur_min_count': '3',
    'cooccur_window': '5',
    # None of the reply-graph probes equals its fallback column name, so each proves its box is read.
    'reply_author_col': '人',
    'reply_floor_col': '层',
    'reply_parent_col': '父',
    'reply_article_col': '文',
    # None equals its fallback: platform '平台' vs default 'platform', agg 'sum' vs 'mean', and the
    # value probe is a name (blank would be indistinguishable from an untested box).
    'compare_platform_col': '平台',
    'compare_value_col': '分数',
    'compare_agg': 'sum',
    # The forecast's boxes: none of these is the value an untouched form falls back to, and
    # ``forecast_alpha`` is 0.4 rather than 0 because a probe the normalizer would drop (a falsy
    # number) cannot show that the field reached the step.
    'forecast_period_col': '期',
    'forecast_value_col': '指数',
    'forecast_method': 'holt',
    'forecast_horizon': '2',
    'forecast_window': '4',
    'forecast_alpha': '0.4',
    'forecast_beta': '0.2',
    'forecast_season': '3',
    'forecast_gamma': '0.4',
    'forecast_min_periods': '5',
    'alert_period_col': '期',
    'alert_index_col': '指数',
    'alert_intensity_col': '强度',
    'alert_volume_col': '数量',
    'alert_streak': '3',
    'alert_swing': '0.3',
    'alert_heating': '0.25',
    'alert_volume_floor': '0.5',
}


class TestPanelFieldsAndNormalizerKeysAgree:
    """The browser's field names and the normalizer's ``params.get`` keys.

    ``_normalize_analysis_params`` reads its keys by hand-typed string, and
    ``renderAnalysisSettings`` writes them by hand-typed string, one block per
    operation. A field named differently on the two sides is not a crash: the
    operator silently keeps its own default while the panel shows a choice. That
    is the drift this contract stops, in both directions:

    * every field a block writes must change the kwargs it produces (leave-one-out),
    * no key outside that block's fields may change them (the whole field
      vocabulary of the panel is offered to each operation instead).
    """

    def test_the_panel_has_a_block_for_every_registered_operation(self):
        from capabilities_kernel import registry as kernel

        blocks = _panel_blocks()
        rendered = {op for ops, _fields in blocks if ops for op in ops}
        declared = {row['id'] for row in kernel.operator_entries() if row.get('panel')}
        assert rendered | declared == set(_registry()), (
            'a block renders for an operation that does not exist (or none does)'
        )
        assert not (rendered & declared), (
            f'an operation is both declared and hand-written: {sorted(rendered & declared)}'
        )
        # The part of the form that is not per-operation is the operation picker.
        head = [fields for ops, fields in blocks if ops is None]
        assert head == [['operation']], head

    @pytest.mark.parametrize('op', sorted(_registry()))
    def test_every_field_the_panel_writes_changes_the_kwargs(self, app_module, op):
        fields = sorted(_panel_fields(op))
        assert fields, f'{op} has no writable field in the panel'
        assert set(fields) <= set(PANEL_VALUE), f'no probe value for {sorted(set(fields) - set(PANEL_VALUE))}'
        full = _normalize(op, {key: PANEL_VALUE[key] for key in fields})
        for field in fields:
            without = _normalize(op, {k: PANEL_VALUE[k] for k in fields if k != field})
            assert without != full, f'{op}.{field} is written by the panel and ignored by the normalizer'

    @pytest.mark.parametrize('op', sorted(_registry()))
    def test_no_key_outside_the_panel_changes_the_kwargs(self, app_module, op):
        fields = sorted(_panel_fields(op))
        full = _normalize(op, {key: PANEL_VALUE[key] for key in fields})
        for stray in sorted(set(PANEL_VALUE) - set(fields)):
            probe = _normalize(op, {**{key: PANEL_VALUE[key] for key in fields}, stray: PANEL_VALUE[stray]})
            assert probe == full, f'{op} reads {stray}, which its panel block never writes'

    def test_the_operation_picker_is_read_by_the_executor(self, app_module):
        """``operation`` is the one field outside the kwargs: the executor reads it
        to choose which branch of the normalizer runs, so a panel that renamed it
        would leave every node configured but inert.
        """
        assert _normalize('drop_null', {'operation': 'sort_rows'}) == {'columns': [], 'how': 'any'}


# ─── step order through the endpoint ───────────────────────────────────


class TestStepOrderIsTheAnswer:
    """The report the endpoint answers with is in the order the steps were sent.

    The console prints one line per entry of it, so the browser's step order has
    to survive the round trip — and ``run_pipeline`` is the only code that decides
    what "then" means. The chain is chosen so that each step only does something
    because of the one before it: a rename, then a filter on the new name, then a
    descending sort, then a de-duplication.
    """

    def test_the_report_the_endpoint_answers_is_in_the_order_the_steps_were_sent(self, client, app_module, paste):
        dataset_id = paste(FILTER_TABLE, name='ordered-steps.csv')
        steps = (
            _step('rename_columns', {'mapping': {'城市': 'city'}})
            + _step('filter_rows', {'column': 'city', 'op': 'contains', 'value': '京'})
            + _step('sort_rows', {'column': '序号', 'ascending': False})
            + _step('drop_duplicates', {'columns': ['city']})
        )
        body = client.post('/api/analysis/run', json={'dataset_id': dataset_id, 'steps': steps}).get_json()
        assert [step['op'] for step in body['report']] == [step['op'] for step in steps]
        assert [step['rows_before'] for step in body['report']] == [5, 5, 2, 2]
        assert [step['rows_after'] for step in body['report']] == [5, 2, 2, 1]
        # The filter could only have found 京 because the rename ran first, and the
        # descending sort decided *which* 北京 row the de-duplication kept.
        assert [row['city'] for row in body['preview']] == ['北京']
        assert [row['序号'] for row in body['preview']] == [4]

    def test_the_same_steps_in_another_order_are_refused_not_silently_unfiltered(self, client, paste):
        """Reversing the first two steps asks the filter to read a column the rename
        has not produced yet.

        It used to keep all five rows and answer 200, which is the same lie in a
        different clothes: the pipeline reported the filter's result while returning
        the unfiltered table. The order still decides — that is the point — but a
        step whose column does not exist where it runs is now an error naming it.
        """
        dataset_id = paste(FILTER_TABLE, name='reordered-steps.csv')
        steps = _step('filter_rows', {'column': 'city', 'op': 'contains', 'value': '京'}) + _step(
            'rename_columns', {'mapping': {'城市': 'city'}}
        )
        response = client.post('/api/analysis/run', json={'dataset_id': dataset_id, 'steps': steps})
        assert response.status_code == 400, response.get_json()
        error = response.get_json()['error']
        assert 'city' in error and 'filter_rows' in error, error

    def test_the_forward_order_still_filters_after_the_rename(self, client, paste):
        """The other direction, unchanged: the same two steps, wired so the column is
        there by the time it is read.
        """
        dataset_id = paste(FILTER_TABLE, name='ordered-steps.csv')
        steps = _step('rename_columns', {'mapping': {'城市': 'city'}}) + _step(
            'filter_rows', {'column': 'city', 'op': 'contains', 'value': '京'}
        )
        body = client.post('/api/analysis/run', json={'dataset_id': dataset_id, 'steps': steps}).get_json()
        assert body['row_count'] == 2, body['preview']
