"""The academic verbs as operations: analysis, chart, bibliometrics and paper.

Each case runs the registry the way a host does — ``operations.run`` with a caller context — so it
also proves the operation ids, annotations and refusal codes, not only the service underneath.
"""

from __future__ import annotations

import pandas as pd
import pytest
from capabilities_kernel import operations
from capabilities_kernel.operations import OperationError

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _registered():
    from surfaces import register_all

    register_all()


def _call(operation_id: str, args: dict) -> dict:
    operation = operations.get(operation_id)
    assert operation is not None, operation_id
    return operations.run(operation, args, {'caller': 'test'})


def _register(frame: pd.DataFrame, name: str = 'table') -> str:
    from runtime.stores import _register_dataset

    from services.datasets.store import SOURCE_UPLOAD

    return _register_dataset(frame, name=name, source=SOURCE_UPLOAD)


class TestAnalysisRun:
    def test_it_stores_the_cleaned_table_as_a_new_dataset(self):
        source = _register(pd.DataFrame({'正文': ['a', 'a', 'b'], 'x': [1, 1, 2]}), 'raw')
        result = _call('analysis.run', {'dataset_id': source, 'steps': [{'op': 'drop_duplicates'}]})
        assert result['ok'] is True
        assert result['row_count'] == 2
        assert result['dataset_id'] != source
        assert result['report'][0]['op'] == 'drop_duplicates'

    def test_a_model_step_is_refused_by_name(self):
        source = _register(pd.DataFrame({'正文': ['a'], 'x': [1]}), 'raw')
        with pytest.raises(OperationError) as refused:
            _call('analysis.run', {'dataset_id': source, 'steps': [{'op': 'topic_label'}]})
        assert refused.value.code == 'analysis.needsWorkflow'
        assert 'topic_label' in refused.value.message

    def test_a_malformed_step_list_is_refused_rather_than_walked(self):
        source = _register(pd.DataFrame({'正文': ['a']}), 'raw')
        with pytest.raises(OperationError) as refused:
            _call('analysis.run', {'dataset_id': source, 'steps': 'drop_duplicates'})
        assert refused.value.code == 'analysis.stepsInvalid'

    def test_an_unknown_dataset_is_named(self):
        with pytest.raises(OperationError) as refused:
            _call('analysis.run', {'dataset_id': 'missing', 'steps': []})
        assert refused.value.code == 'dataset.unknown'


class TestChartRender:
    def test_it_returns_an_echarts_option_for_a_stored_dataset(self):
        source = _register(pd.DataFrame({'name': ['a', 'b'], 'value': [1, 2]}), 'chart')
        result = _call(
            'chart.render',
            {
                'dataset_id': source,
                'chart_type': 'bar',
                'x_field': 'name',
                'y_field': 'value',
                'emit_latex': False,
                'emit_latex_table': False,
            },
        )
        assert result['ok'] is True and result['engine'] == 'echarts'
        assert result['option'], 'an empty option is not a rendered chart'

    def test_a_missing_column_is_refused_by_name(self):
        source = _register(pd.DataFrame({'name': ['a']}), 'chart')
        with pytest.raises(OperationError) as refused:
            _call(
                'chart.render',
                {
                    'dataset_id': source,
                    'chart_type': 'bar',
                    'x_field': 'name',
                    'y_field': 'no_such_column',
                    'emit_latex': False,
                    'emit_latex_table': False,
                },
            )
        assert refused.value.code == 'chart.invalid'


class TestBiblio:
    def test_the_sources_operation_lists_the_parser_registry(self):
        result = _call('biblio.sources', {})
        assert result['ok'] is True
        assert result['sources'] and result['extensions']

    def test_build_stores_one_row_per_entity(self):
        source = _register(
            pd.DataFrame(
                {
                    '关键词': ['a; b', 'b; c', 'c'],
                    '年份': ['2020', '2021', '2022'],
                    '标题': ['t1', 't2', 't3'],
                    '作者': ['A', 'B', 'C'],
                }
            ),
            'records',
        )
        result = _call('biblio.build', {'dataset_id': source, 'params': {'entity_type': 'keyword'}})
        assert result['ok'] is True
        assert result['shape'] == 'nodes'
        assert result['rows'] == 3
        assert result['dataset_id'] != source

    def test_a_bad_parameter_is_refused_with_its_code(self):
        source = _register(pd.DataFrame({'关键词': ['a'], '年份': ['2020']}), 'records')
        with pytest.raises(OperationError) as refused:
            _call('biblio.build', {'dataset_id': source, 'params': {'entity_type': 'no_such_entity'}})
        assert refused.value.code == 'biblio.invalid'


class TestPaperBuild:
    def test_an_unknown_run_is_refused(self):
        with pytest.raises(OperationError) as refused:
            _call('paper.build', {'run_id': 'no-such-run'})
        assert refused.value.code == 'run.unknown'


class TestReportRender:
    def test_it_writes_the_html_report_for_a_stored_run(self, app_module, data_root):
        from services.runs.store import NODE_DONE, RUN_COMPLETED

        store = app_module.get_run_store()
        store.start_run('run-report-op', 'op-wf', 'fp-op', node_total=1)
        store.begin_node('run-report-op', 'n1', 'source', title='data')
        store.append_rows('run-report-op', 'n1', [{'标题': 'a', '数值': 1}, {'标题': 'b', '数值': 2}])
        store.finish_node('run-report-op', 'n1', NODE_DONE)
        store.finish_run('run-report-op', RUN_COMPLETED)

        result = _call('report.render', {'run_id': 'run-report-op', 'title': 'op report'})
        assert result['ok'] is True
        assert result['name'].endswith('.html')
        assert (data_root / 'data' / 'exports' / result['name']).is_file()

    def test_a_model_conclusion_is_refused_rather_than_invented(self):
        with pytest.raises(OperationError) as refused:
            _call('report.render', {'run_id': 'x', 'include_conclusion': True})
        assert refused.value.code == 'report.conclusionUnavailable'

    def test_an_unknown_run_is_refused(self):
        with pytest.raises(OperationError) as refused:
            _call('report.render', {'run_id': 'no-such-run'})
        assert refused.value.code == 'run.unknown'
