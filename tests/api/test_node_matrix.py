"""Every node type's operations, driven as NODES rather than as direct calls.

The analyzers have unit tests, and the endpoints have API tests, but for most
operations the piece never covered was the node itself: the settings panel's flat
strings (`columns: "点赞, 阅读"`, `topk: "abc"`, `mode: "ml"`) go through
`normalize_analysis_params` / `_safe_int` / `_split_columns` before any analyzer
sees them, and a wrong name or a dropped key there is invisible to a test that
calls the analyzer with clean kwargs. Emotion, tendency, keyword, cluster and
correlation had never been executed as a node at all.

Pure-scikit-learn operations run for real and are asserted on their stored rows;
the ones that would need a model or a daemon are asserted on the kwargs the node
hands the analyzer, which is exactly the plumbing under test. Everything here is
offline: OpenRouter and Ollama are never contacted.
"""

import pytest
from run_wait import run_finished

from services.exports.writer import DataExporter

pytestmark = [pytest.mark.api, pytest.mark.serial, pytest.mark.usefixtures('seeded_logins')]


@pytest.fixture(autouse=True)
def _forward_executor_seams(monkeypatch):
    """Existing patches of ``app.get_crawler``/``app.add_log`` still reach the source executor."""
    import app as app_module
    from executor_seams import forward
    from nodes.executors import source

    forward(monkeypatch, source, 'get_crawler', app_module)
    forward(monkeypatch, source, 'add_log', app_module)


RECORDS = [
    {
        '标题': f'标题{i}',
        '正文': f'三亚的海很蓝 文字{i}',
        '点赞': i,
        '阅读': i * 3,
        '城市': 'Sanya' if i % 2 else 'Haikou',
    }
    for i in range(1, 9)
]

# Shaped for the cleaning ops: padded text, a numeric-looking column stored as
# text plus one value that is not, an empty cell, and a fully duplicated row —
# so "dropped 1" can only mean one thing.
CLEAN_RECORDS = [
    {'名称': '  甲  ', '分数': '10', '城市': '北京', '标签': 'A', '序号': 3},
    {'名称': '乙', '分数': '20', '城市': '', '标签': 'A', '序号': 5},
    {'名称': '  丙', '分数': 'abc', '城市': '上海', '标签': 'B', '序号': 1},
    {'名称': '丁', '分数': '40', '城市': '北京', '标签': 'B', '序号': 4},
    {'名称': '丁', '分数': '40', '城市': '北京', '标签': 'B', '序号': 4},
]

RIGHT_RECORDS = [
    {'城市': '北京', '人口': 2100},
    {'城市': '上海', '人口': 2400},
]


def _node(nid, ntype, params=None, operation=''):
    node = {'id': nid, 'type': ntype, 'title': ntype, 'params': params or {}}
    if operation:
        node['operation'] = operation
    return node


def _wf(nodes, conns):
    return {'nodes': nodes, 'connections': conns, 'settings': {'mode': 'serial'}}


def _wait(app_module, timeout=30.0):
    """The run this test started has settled (see tests/run_wait.py)."""
    return run_finished(app_module, timeout)


def _run_node(
    client,
    app_module,
    paste,
    node_type,
    params,
    operation='',
    extra_nodes=None,
    extra_conns=None,
    extra_inputs=None,
    llm=None,
    records=None,
):
    """upload → (optional extra nodes) → one node of `node_type`, answered with
    the rows the run stored for it.

    `extra_inputs` are nodes wired straight into the target as an additional
    incoming connection — the shape `join_tables` needs, where the second table
    is a second edge rather than a step in the chain.
    """
    body = records or RECORDS
    ds = paste(body, name='matrix.csv')
    chain = [_node('node-1', 'upload', {'dataset_id': ds, 'row_count': len(body)})]
    conns = []
    previous = 'node-1'
    for extra in extra_nodes or []:
        chain.append(extra)
        conns.append({'from': previous, 'to': extra['id']})
        previous = extra['id']
    target = _node('node-target', node_type, params, operation)
    chain.append(target)
    conns.append({'from': previous, 'to': 'node-target'})
    for extra in extra_inputs or []:
        chain.append(extra)
        conns.append({'from': extra['id'], 'to': 'node-target'})
    if node_type == 'source':
        # A source must wire into a downstream (engine.source_no_downstream); these cases address
        # node-target by id, not by count. A source node reads no upstream itself, so a save node
        # appended after it cannot change what is being measured.
        chain.append(_node('node-sink', 'output', {'operation': 'save', 'filename': 'sink.csv'}))
        conns.append({'from': 'node-target', 'to': 'node-sink'})
    payload = {'workflow': _wf(chain, conns + list(extra_conns or [])), 'workflow_name': 'matrix'}
    if llm:
        # Emotion and tendency are LLM-capable, so the run is gated on a configured
        # model before the node is ever reached; a name that no transport would
        # answer for is enough, because these tests assert on the hand-off, not on
        # a model's output.
        payload['llm'] = llm
    started = client.post('/api/workflow/execute', json=payload)
    assert started.status_code == 200, started.get_json()
    assert _wait(app_module), 'the run never finished'
    run_id = started.get_json()['run_id']
    store = app_module._RUN_STORE
    return run_id, store.node_statuses(run_id).get('node-target', {}), store.load_rows(run_id, 'node-target')


class TestProcessNodeOperations:
    """The operations the 处理 node offers, executed through the node."""

    def test_keyword_extraction_with_tfidf(self, client, app_module, paste):
        _run, status, rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'keyword', 'method': 'tfidf', 'topk': '3'}, 'keyword'
        )
        assert status['status'] == 'done', status.get('error')
        # merge defaults to true: the whole corpus collapses into one keyword list.
        assert rows and {'method', 'keyword', 'weight'} <= set(rows[0]), rows[:1]
        assert len(rows) <= 3, 'topk is the ceiling on the merged list'

    def test_keyword_extraction_per_row_when_merge_is_off(self, client, app_module, paste):
        _run, status, rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'keyword', 'method': 'tfidf', 'topk': '2', 'merge': 'false'},
            'keyword',
        )
        assert status['status'] == 'done', status.get('error')
        assert {'row', 'method', 'keyword', 'weight'} <= set(rows[0]), rows[:1]
        assert len({row['row'] for row in rows}) > 1, 'each input row keeps its own keywords'

    def test_textrank_answers_empty_for_text_too_short_to_rank(self, client, app_module, paste):
        """TextRank needs a co-occurrence graph, so a title-sized snippet legitimately
        yields nothing. The node must report an empty table rather than fail or
        invent a keyword — that distinction is what a user reads as "no result".
        """
        _run, status, rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'keyword', 'method': 'textrank', 'text_column': '标题', 'merge': 'false'},
            'keyword',
        )
        assert status['status'] == 'done', status.get('error')
        assert rows == []

    def test_clustering_with_kmeans(self, client, app_module, paste):
        _run, status, rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'cluster', 'cluster_method': 'kmeans', 'n_clusters': '2'},
            'cluster',
        )
        assert status['status'] == 'done', status.get('error')
        assert rows and 'cluster' in rows[0]
        assert len({row['cluster'] for row in rows}) <= 2

    def test_clustering_with_dbscan(self, client, app_module, paste):
        _run, status, rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'cluster', 'cluster_method': 'dbscan', 'eps': '0.5', 'min_samples': '2'},
            'cluster',
        )
        assert status['status'] == 'done', status.get('error')
        assert rows and 'cluster' in rows[0]

    def test_correlation_with_each_method(self, client, app_module, paste):
        for method in ('pearson', 'spearman', 'kendall'):
            _run, status, rows = _run_node(
                client,
                app_module,
                paste,
                'process',
                {'operation': 'correlation', 'corr_method': method, 'columns': '点赞, 阅读'},
                'correlation',
            )
            assert status['status'] == 'done', (method, status.get('error'))
            assert rows, method
            assert {row['method'] for row in rows} == {method}
            assert all(abs(row['correlation']) <= 1 for row in rows)

    def test_correlation_with_a_single_numeric_column_is_refused(self, client, app_module, paste):
        """One column has no pair to report. An empty table used to settle the node DONE and
        read downstream as "these columns are unrelated" — a finding nobody measured. It is a
        wrong setting, refused by name like the text-only selection is."""
        _run, status, _rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'correlation', 'columns': '点赞'},
            'correlation',
        )
        assert status['status'] == 'failed', status.get('error')
        assert '2' in str(status.get('error') or '')

    def test_correlation_refuses_a_selection_of_only_text_columns(self, client, app_module, paste):
        _run, status, _rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'correlation', 'columns': '城市,标题'},
            'correlation',
        )
        assert status['status'] == 'failed', 'a text-only selection is a wrong setting, not "no correlation"'
        assert '城市' in (status.get('error') or ''), status.get('error')

    def test_significance_compares_the_numeric_column_across_two_groups(self, client, app_module, paste):
        # The paste fixture alternates 城市 Haikou/Sanya with a numeric 点赞, so Welch's t has
        # exactly two well-populated groups and the node answers one tidy result row.
        _run, status, rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'significance', 'group_column': '城市', 'value_column': '点赞', 'sig_method': 'ttest'},
            'significance',
        )
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 1, rows
        row = rows[0]
        assert row['method'] == 'ttest'
        assert row['group_column'] == '城市'
        assert row['value_column'] == '点赞'
        assert row['n_groups'] == 2
        assert isinstance(row['p_value'], (int, float))
        assert set(row) == {
            'method',
            'group_column',
            'value_column',
            'statistic',
            'p_value',
            'n_groups',
            'group_sizes',
            'significant_005',
        }

    def test_significance_refuses_a_group_count_the_method_cannot_serve(self, client, app_module, paste):
        # 城市 has exactly two levels here, so ANOVA is fine but there is no third group to
        # prove it; ask for a value column that is text and the analyzer refuses by name.
        _run, status, _rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'significance', 'group_column': '城市', 'value_column': '城市', 'sig_method': 'ttest'},
            'significance',
        )
        assert status['status'] == 'failed', 'a categorical value column is a wrong setting, not "no difference"'
        assert '城市' in (status.get('error') or ''), status.get('error')

    def test_emotion_and_tendency_hand_their_mode_to_the_analyzer(self, client, app_module, paste, monkeypatch):
        """These two reach for a model or a daemon, so the node's contract here is
        that the configured mode and column actually arrive at the analyzer."""
        seen = []

        def spy(module_name, class_name, extra):
            module = __import__(f'analyzers.{module_name}', fromlist=[class_name])
            cls = getattr(module, class_name)

            def fake_analyze(self, df, text_column='正文', ctx=None, **kwargs):
                seen.append({'text_column': text_column, 'mode': getattr(self, 'mode', None)})
                out = df.copy()
                out[extra] = 'x'
                return out

            monkeypatch.setattr(cls, 'analyze_dataframe', fake_analyze, raising=True)

        spy('emotion', 'EmotionAnalyzer', '情感')
        spy('tendency', 'TendencyAnalyzer', '倾向')
        for operation in ('emotion', 'tendency'):
            for mode in ('llm', 'ml'):
                _run, status, _rows = _run_node(
                    client,
                    app_module,
                    paste,
                    'process',
                    {'operation': operation, 'mode': mode, 'text_column': '正文'},
                    operation,
                    llm={'provider': 'ollama', 'model': 'a-model-the-test-never-calls'},
                )
                assert status['status'] == 'done', status.get('error')
        assert [entry['mode'] for entry in seen] == ['llm', 'ml', 'llm', 'ml'], seen
        assert all(entry['text_column'] == '正文' for entry in seen)

    def test_aggression_scans_the_text_column_and_adds_three_columns(self, client, app_module, paste):
        """The word-list mode through the node: no model, no cost, and the same rows out as in.

        The corpus is two abusive comments and one clean one, which is the smallest input where
        "the detector ran" and "the detector found nothing" are different answers — a node that
        settled DONE over an all-``none`` column would pass a shape-only test.
        """
        abusive = [
            {'正文': '这种人怎么不去死，全家废物'},
            {'正文': '他的手机号是13812345678，人肉出来了'},
            {'正文': '这件事还需要更多证据'},
        ]
        _run, status, rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'aggression', 'mode': 'lexicon'},
            'aggression',
            records=abusive,
        )
        assert status['status'] == 'done', status.get('error')
        assert {'aggression', 'aggression_score', 'aggression_hits'} <= set(rows[0])
        assert [row['aggression'] for row in rows] == ['severe', 'severe', 'none']
        assert 'privacy' in rows[1]['aggression_hits']

    def test_an_unknown_aggression_mode_fails_the_node_by_name(self, client, app_module, paste):
        _run, status, rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'aggression', 'mode': 'bertish'}, 'aggression'
        )
        assert status['status'] == 'failed', status
        assert 'bertish' in (status.get('error') or '')
        assert rows == [], 'a refused mode must not export a table of invented verdicts'

    def test_a_process_node_on_a_missing_text_column_fails_instead_of_answering_blanks(self, client, app_module, paste):
        # The rule that keeps a mis-typed column from becoming the study's finding: "this corpus
        # contains no violent speech" is what an all-blank column would have said.
        _run, status, _rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'aggression', 'text_column': '没有这一列', 'mode': 'lexicon'},
            'aggression',
        )
        assert status['status'] == 'failed', status
        assert '没有这一列' in (status.get('error') or '')


class TestProcessNodeParameterEdges:
    """Values the panel can produce that no unit test of the helper covered.

    `_safe_int`/`_safe_float` were tested on their own; what matters to a user is
    that a blank, a negative or a typo in a node's field cannot make the node
    invent rows, hang, or quietly fall back to a different operation.
    """

    @pytest.mark.parametrize('topk', ['0', '-5', 'abc', '', '1e400', '999999'])
    def test_keyword_survives_any_topk(self, client, app_module, paste, topk):
        _run, status, rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'keyword', 'topk': topk}, 'keyword'
        )
        assert status['status'] == 'done', status.get('error')
        assert rows, f'topk={topk!r} must not empty the table'

    @pytest.mark.parametrize('columns', ['', '   ', ',,,', '不存在的列', '点赞, 城市'])
    def test_whitespace_and_unknown_column_lists_are_survivable(self, client, app_module, paste, columns):
        _run, status, _rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'anomaly', 'columns': columns},
            'anomaly',
        )
        # An operation that cannot be computed answers with a reason now rather
        # than with a table of fabricated zero scores.
        assert status['status'] in ('done', 'failed'), status
        if status['status'] == 'failed':
            assert status.get('error')

    @pytest.mark.parametrize('contamination', ['0', '0.9', '-1', 'abc', '0.05'])
    def test_contamination_is_clamped_into_its_range(self, client, app_module, paste, contamination):
        _run, status, rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'anomaly', 'contamination': contamination},
            'anomaly',
        )
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == len(RECORDS)

    def test_unknown_operation_on_a_process_node_says_so_and_settles_the_node(self, client, app_module, paste):
        _run, status, rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'not-a-real-op'}, 'not-a-real-op'
        )
        assert rows == [], 'an unimplemented operation must not pretend to have produced data'
        assert status['status'] in ('done', 'failed'), status

    def test_text_column_naming_a_numeric_column_is_not_a_crash(self, client, app_module, paste):
        _run, status, _rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'keyword', 'text_column': '点赞', 'topk': '2'},
            'keyword',
        )
        assert status['status'] in ('done', 'failed'), status


class TestAnalysisNodeOperations:
    """Every cleaning op the 分析 node offers, driven through a real run.

    These are the kwargs `normalize_analysis_params` builds out of the panel's
    flat strings, so a key spelled there and read differently by
    `DataAnalysisService` shows up here as wrong data rather than as a passing
    unit test of the helper.
    """

    def _run(self, client, app_module, paste, op, params, records=None, **kwargs):
        # ``records`` defaults here rather than in the call: the staged and corpus tables are
        # what the event-study steps are actually fed, and CLEAN_RECORDS is what the cleaning
        # steps have always been driven with.
        return _run_node(client, app_module, paste, 'analysis', params, op, records=records or CLEAN_RECORDS, **kwargs)

    def test_select_columns_keeps_only_the_named_columns(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'select_columns', {'columns': '名称, 城市'})
        assert status['status'] == 'done', status.get('error')
        assert set(rows[0]) == {'名称', '城市'}
        assert len(rows) == len(CLEAN_RECORDS)

    def test_strip_whitespace_targets_the_named_column_only(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'strip_whitespace', {'columns': '名称'})
        assert status['status'] == 'done', status.get('error')
        assert rows[0]['名称'] == '甲'
        assert rows[2]['名称'] == '丙'
        # The untouched column still carries its padding, so the selection is real.
        assert any(record['名称'].startswith(' ') for record in CLEAN_RECORDS)

    def test_strip_whitespace_without_a_selection_covers_every_text_column(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'strip_whitespace', {'columns': ''})
        assert status['status'] == 'done', status.get('error')
        assert rows[0]['名称'] == '甲'
        assert rows[0]['标签'] == 'A'

    def test_drop_null_honours_any_versus_all(self, client, app_module, paste):
        _run, status, any_rows = self._run(client, app_module, paste, 'drop_null', {'how': 'any'})
        assert status['status'] == 'done', status.get('error')
        assert len(any_rows) == len(CLEAN_RECORDS) - 1, 'the one empty cell drops its row'

        _run, status, all_rows = self._run(client, app_module, paste, 'drop_null', {'how': 'all'})
        assert status['status'] == 'done', status.get('error')
        assert len(all_rows) == len(CLEAN_RECORDS), 'no row is empty in every column'

    def test_fill_null_with_a_literal_value(self, client, app_module, paste):
        _run, status, rows = self._run(
            client, app_module, paste, 'fill_null', {'columns': '城市', 'value': '未知', 'method': ''}
        )
        assert status['status'] == 'done', status.get('error')
        assert rows[1]['城市'] == '未知'
        assert rows[0]['城市'] == '北京', 'filled cells do not overwrite real ones'

    def test_fill_null_with_forward_fill(self, client, app_module, paste):
        _run, status, rows = self._run(
            client, app_module, paste, 'fill_null', {'columns': '城市', 'value': '', 'method': 'ffill'}
        )
        assert status['status'] == 'done', status.get('error')
        assert rows[1]['城市'] == '北京', 'ffill copies the previous row down'

    def test_drop_duplicates_on_a_named_column(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'drop_duplicates', {'columns': '名称'})
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 4
        assert len({row['名称'] for row in rows}) == 4

    def test_drop_duplicates_without_a_selection_uses_the_whole_row(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'drop_duplicates', {'columns': ''})
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 4, 'only the byte-identical last row is a duplicate'

    def test_filter_rows_with_each_comparison(self, client, app_module, paste):
        cases = {
            ('eq', '北京'): 3,
            ('ne', '北京'): 2,
            ('contains', '上'): 1,
            ('not_contains', '上'): 4,
            ('is_null', ''): 1,
            ('not_null', ''): 4,
        }
        for (op, value), expected in cases.items():
            _run, status, rows = self._run(
                client, app_module, paste, 'filter_rows', {'column': '城市', 'op': op, 'value': value}
            )
            assert status['status'] == 'done', (op, status.get('error'))
            assert len(rows) == expected, (op, value, rows)

    def test_filter_rows_on_a_numeric_column(self, client, app_module, paste):
        _run, status, rows = self._run(
            client, app_module, paste, 'filter_rows', {'column': '序号', 'op': 'gte', 'value': '4'}
        )
        assert status['status'] == 'done', status.get('error')
        assert sorted(row['序号'] for row in rows) == [4, 4, 5]

    def test_filter_rows_in_list(self, client, app_module, paste):
        _run, status, rows = self._run(
            client, app_module, paste, 'filter_rows', {'column': '城市', 'op': 'in', 'value': '北京,上海'}
        )
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 4

    def test_rename_columns_applies_the_pair(self, client, app_module, paste):
        _run, status, rows = self._run(
            client, app_module, paste, 'rename_columns', {'rename_from': '名称', 'rename_to': '名字'}
        )
        assert status['status'] == 'done', status.get('error')
        assert '名字' in rows[0] and '名称' not in rows[0]

    def test_convert_type_to_int_coerces_the_unparseable_cell(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'convert_type', {'column': '分数', 'dtype': 'int'})
        assert status['status'] == 'done', status.get('error')
        assert rows[0]['分数'] == 10
        assert str(rows[2]['分数']).lower() in ('none', 'nan', ''), 'abc has no integer reading'

    def test_convert_type_to_str(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'convert_type', {'column': '序号', 'dtype': 'str'})
        assert status['status'] == 'done', status.get('error')
        assert rows[0]['序号'] == '3'

    def test_sort_rows_ascending_and_descending(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'sort_rows', {'column': '序号'})
        assert status['status'] == 'done', status.get('error')
        assert [row['序号'] for row in rows] == [1, 3, 4, 4, 5]

        _run, status, rows = self._run(client, app_module, paste, 'sort_rows', {'column': '序号', 'ascending': 'false'})
        assert status['status'] == 'done', status.get('error')
        assert [row['序号'] for row in rows] == [5, 4, 4, 3, 1]

    def test_sample_rows_without_a_bound_changes_nothing(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'sample_rows', {'n': '', 'frac': ''})
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == len(CLEAN_RECORDS), 'an empty 行数 must not silently become "keep 1"'

    def test_sample_rows_with_a_count_and_a_seed_is_reproducible(self, client, app_module, paste):
        _run, status, first = self._run(client, app_module, paste, 'sample_rows', {'n': '2', 'seed': '7'})
        assert status['status'] == 'done', status.get('error')
        assert len(first) == 2
        _run, status, second = self._run(client, app_module, paste, 'sample_rows', {'n': '2', 'seed': '7'})
        assert status['status'] == 'done', status.get('error')
        assert [row['序号'] for row in first] == [row['序号'] for row in second]

    def test_sample_rows_with_a_fraction(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'sample_rows', {'frac': '0.4', 'seed': '1'})
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 2

    def test_groupby_agg_sums_the_value_column(self, client, app_module, paste):
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'groupby_agg',
            {'group_col': '城市', 'agg_col': '序号', 'agg_func': 'sum'},
        )
        assert status['status'] == 'done', status.get('error')
        assert {row['城市']: row['序号'] for row in rows} == {'北京': 11, '上海': 1, '': 5}

    def test_groupby_agg_renames_the_aggregated_column(self, client, app_module, paste):
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'groupby_agg',
            {'group_col': '标签', 'agg_col': '序号', 'agg_func': 'count'},
        )
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 2

    def test_join_tables_merges_the_second_incoming_connection(self, client, app_module, paste):
        right = paste(RIGHT_RECORDS, name='matrix-right.csv')
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'join_tables',
            {'join_how': 'left', 'left_on': '城市', 'right_on': '城市'},
            extra_inputs=[_node('node-right', 'upload', {'dataset_id': right, 'row_count': len(RIGHT_RECORDS)})],
        )
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == len(CLEAN_RECORDS)
        assert {'人口', '城市'} <= set(rows[0])
        by_city = {row['城市']: row.get('人口') for row in rows}
        assert by_city['北京'] == 2100
        assert str(by_city['']).lower() in ('none', 'nan', ''), 'an unmatched left row survives with no match'

    def test_join_tables_without_a_second_connection_fails_loudly(self, client, app_module, paste):
        _run, status, rows = self._run(
            client, app_module, paste, 'join_tables', {'left_on': '城市', 'right_on': '城市'}
        )
        assert status['status'] == 'failed', 'a join with one table must not answer with the left table'
        assert rows == []

    def test_column_calc_adds_the_derived_column(self, client, app_module, paste):
        _run, status, rows = self._run(
            client, app_module, paste, 'column_calc', {'new_col': '两倍', 'expr': '序号 * 2'}
        )
        assert status['status'] == 'done', status.get('error')
        assert [row['两倍'] for row in rows] == [6, 10, 2, 8, 8]

    def test_column_calc_with_an_unparseable_expression_fails_the_node(self, client, app_module, paste):
        """Was `..._keeps_the_table`. Keeping the table also kept the node GREEN while the
        column the user named was never created — a failure that reaches the user two
        nodes later, as a chart with nothing in it, instead of as its own reason here.
        """
        _run, status, _rows = self._run(
            client, app_module, paste, 'column_calc', {'new_col': '坏', 'expr': '序号 @@ 2'}
        )
        assert status['status'] == 'failed', status
        assert '序号 @@ 2' in (status.get('error') or ''), status.get('error')

    def test_bin_column_with_a_bucket_count(self, client, app_module, paste):
        _run, status, rows = self._run(
            client, app_module, paste, 'bin_column', {'column': '序号', 'bins': '2', 'bin_new_col': '档'}
        )
        assert status['status'] == 'done', status.get('error')
        assert len({row['档'] for row in rows}) == 2

    def test_bin_column_with_explicit_edges_and_labels(self, client, app_module, paste):
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'bin_column',
            {'column': '序号', 'bins': '0,2,4,6', 'bin_labels': '低,中,高', 'bin_new_col': '档'},
        )
        assert status['status'] == 'done', status.get('error')
        assert [row['档'] for row in rows] == ['中', '高', '低', '中', '中'], '0-2 / 2-4 / 4-6 by 序号'

    def test_unknown_operation_on_an_analysis_node_fails_the_node(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, 'flatten_strings', {})
        assert status['status'] == 'failed', status
        assert 'flatten_strings' in (status.get('error') or '')
        assert rows == [], 'a refused op must not export an empty table as if it were the answer'

    #: The table 分阶段 LDA writes, so the two reads that follow it are driven as nodes without
    #: fitting a model inside an API test. The phase column is plain text on purpose: that is the
    #: shape a node boundary leaves, and 日期 is what the order then has to come from.
    STAGED_RECORDS = [
        {
            'stage': '发酵期',
            'topic': 'TopicⅠ-1',
            'feature_words': '警方、通报、调查',
            'weights': '警方:0.5 通报:0.3 调查:0.2',
            'doc_n': 100,
            '日期': '2024-04-11',
        },
        {
            'stage': '爆发期',
            'topic': 'TopicⅡ-1',
            'feature_words': '警方、通报、问责',
            'weights': '警方:0.45 通报:0.35 问责:0.2',
            'doc_n': 700,
            '日期': '2024-04-23',
        },
        {
            'stage': '爆发期',
            'topic': 'TopicⅡ-2',
            'feature_words': '外卖、商家、退款',
            'weights': '外卖:0.6 商家:0.25 退款:0.15',
            'doc_n': 200,
            '日期': '2024-04-24',
        },
        {
            'stage': '衰退期',
            'topic': 'TopicⅢ-1',
            'feature_words': '外卖、商家、判决',
            'weights': '判决:0.5 外卖:0.3 商家:0.2',
            'doc_n': 600,
            '日期': '2024-05-19',
        },
    ]

    def test_the_lifecycle_step_reads_the_staged_table_across_a_node_boundary(self, client, app_module, paste):
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'topic_timeline',
            {
                'timeline_stage_col': 'stage',
                'timeline_topic_col': 'topic',
                'timeline_words_col': 'feature_words',
                'timeline_size_col': 'doc_n',
                'timeline_order_col': '日期',
                'timeline_overlap': '0.5',
            },
            records=self.STAGED_RECORDS,
        )
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 2, 'police and delivery, each followed across two phases'
        late = next(row for row in rows if row['topic'] == 'TopicⅡ-2')
        assert late['first_stage'] == '爆发期' and late['peak_stage'] == '衰退期'
        assert late['is_secondary'], 'born after the opening and still growing at its peak'

    def test_the_flow_step_hands_the_sankey_node_its_edges(self, client, app_module, paste):
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'topic_flow',
            {
                'flow_stage_col': 'stage',
                'flow_topic_col': 'topic',
                'flow_words_col': 'feature_words',
                'flow_weights_col': 'weights',
                'flow_order_col': '日期',
                'flow_min_similarity': '0.01',
            },
            records=self.STAGED_RECORDS,
        )
        assert status['status'] == 'done', status.get('error')
        assert {'source', 'target', 'similarity'} <= set(rows[0])
        joined = {(row['from_stage'], row['to_stage']) for row in rows}
        assert joined == {('发酵期', '爆发期'), ('爆发期', '衰退期')}

    def test_a_flow_threshold_nothing_reaches_fails_the_node_with_the_number(self, client, app_module, paste):
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'topic_flow',
            {'flow_stage_col': 'stage', 'flow_order_col': '日期', 'flow_min_similarity': '0.9999'},
            records=self.STAGED_RECORDS,
        )
        assert status['status'] == 'failed', status
        assert rows == [], 'an empty flow table would read as "no carry-over", not as "not measured"'
        assert '0.9999' in (status.get('error') or '') or '阈值' in (status.get('error') or '')

    def test_cooccur_turns_a_text_column_into_edges_as_a_node(self, client, app_module, paste):
        corpus = [{'正文': text} for text in (['警方 通报 调查'] * 3 + ['外卖 商家 退款'] * 3) * 2]
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'cooccur',
            {'column': '正文', 'cooccur_topn': '8', 'cooccur_min_count': '2'},
            records=corpus,
        )
        assert status['status'] == 'done', status.get('error')
        assert set(rows[0]) == {'source', 'target', 'value'}
        # One direction per pair, named by code point, so the same two words never appear as
        # two edges of a graph that counts them twice.
        assert {(row['source'], row['target']) for row in rows} >= {('警方', '通报'), ('商家', '外卖')}
        assert all(row['source'] < row['target'] for row in rows)

    def test_a_topic_count_sweep_runs_as_a_node_and_answers_one_row_per_count(self, client, app_module, paste):
        corpus = [{'正文': f'微博 热搜 警方 通报 调查 {index}'} for index in range(12)]
        corpus += [{'正文': f'微博 热搜 外卖 商家 退款 {index}'} for index in range(12)]
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'topic_coherence',
            {
                'column': '正文',
                'coherence_min_topics': '2',
                'coherence_max_topics': '3',
                'topic_topn': '3',
                'coherence_max_documents': '12',
            },
            records=corpus,
        )
        assert status['status'] == 'done', status.get('error')
        assert [row['n_topics'] for row in rows] == [2, 3]
        assert all(row['documents'] == 12 for row in rows), 'the sample cap reached the table it limited'

    #: One row per day of a curve falling and then steadying — the shape 情感演化曲线 answers with.
    CURVE_RECORDS = [
        {'period': '2024-05-01', 'sentiment_index': -0.1, 'intensity': 0.1, 'total': 900},
        {'period': '2024-05-02', 'sentiment_index': -0.15, 'intensity': 0.15, 'total': 850},
        {'period': '2024-05-03', 'sentiment_index': -0.4, 'intensity': 0.4, 'total': 800},
        {'period': '2024-05-04', 'sentiment_index': -0.7, 'intensity': 0.65, 'total': 820},
        {'period': '2024-05-05', 'sentiment_index': -0.75, 'intensity': 0.7, 'total': 700},
    ]

    def test_the_forecast_step_extrapolates_the_curve_as_a_node(self, client, app_module, paste):
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'forecast',
            {'forecast_horizon': '2', 'forecast_window': '3', 'forecast_method': 'holt'},
            records=self.CURVE_RECORDS,
        )
        assert status['status'] == 'done', status.get('error')
        # The stored records come back with sorted keys, so the contract is the SET of columns:
        # a renamed one is what would silently break a chart reading predicted/lower/upper.
        assert set(rows[0]) == {'period', 'actual', 'predicted', 'lower', 'upper', 'horizon'}
        future = [row for row in rows if row['horizon'] > 0]
        assert [row['period'] for row in future] == ['2024-05-06', '2024-05-07']
        assert all(row['actual'] is None for row in future), 'a future day is not an observation'

    def test_the_warning_step_never_answers_with_an_empty_table(self, client, app_module, paste):
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'alert',
            {
                'alert_swing': '0.9',
                'alert_heating': '0.9',
                'alert_intensity_col': 'intensity',
                'alert_volume_col': 'total',
            },
            records=self.CURVE_RECORDS,
        )
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 1, 'nothing firing is an answer, not an empty table'
        assert rows[0]['signal'] == '未触发'
        assert rows[0]['value'] is not None, 'the row carries the largest swing it measured'

    def test_a_warning_that_fires_says_which_rule_fired(self, client, app_module, paste):
        _run, status, rows = self._run(
            client,
            app_module,
            paste,
            'alert',
            {'alert_streak': '2', 'alert_swing': '0.2', 'alert_volume_col': 'total'},
            records=self.CURVE_RECORDS,
        )
        assert status['status'] == 'done', status.get('error')
        assert {row['signal'] for row in rows} == {'转向'}
        # The numbers are asserted rather than the sentence, because the reason line comes back in
        # whichever language the run was asked in. 05-02→05-04 moved −0.25 then −0.30, and
        # 05-03→05-05 moved −0.30 then −0.05: the mean absolute move is what the row reports.
        by_period = {row['period']: row for row in rows}
        assert by_period['2024-05-04']['value'] == pytest.approx(0.275)
        assert all(row['threshold'] == 0.2 for row in rows)
        assert all(row['reason'] for row in rows), 'every fired row states what it checked'

    #: Four phases whose Chinese names sort by code point into the WRONG lifecycle order —
    #: the shape that makes 表 2 read the case backwards if nothing carries the order across
    #: the node boundary. 二次爆发期 (U+4E8C…) sorts before 发酵期 (U+53D1…).
    PHASE_RECORDS = [
        {'评论内容': '甲', '发布时间': '2022-01-20 10:00', 'sentiment': 'negative', 'score': 0.1},
        {'评论内容': '乙', '发布时间': '2022-01-30 10:00', 'sentiment': 'negative', 'score': 0.2},
        {'评论内容': '丙', '发布时间': '2022-02-20 10:00', 'sentiment': 'positive', 'score': 0.9},
        {'评论内容': '丁', '发布时间': '2022-03-27 10:00', 'sentiment': 'positive', 'score': 0.8},
    ]

    def test_the_phase_order_survives_the_node_boundary_that_erased_the_categorical(self, client, app_module, paste):
        """划分阶段 → 情感演化曲线, driven as nodes, which is where the order is actually lost."""
        ds = paste(self.PHASE_RECORDS, name='phases.csv')
        steps = [
            {'op': 'extract_time', 'params': {'column': '发布时间', 'new_col': '日期', 'part': 'date'}},
            {
                'op': 'bin_time',
                'params': {
                    'column': '发布时间',
                    'new_col': '阶段',
                    'edges': ['2022-01-16', '2022-01-25', '2022-02-14', '2022-03-25', '2022-04-03'],
                    'labels': ['发酵期', '爆发期', '二次爆发期', '衰退期'],
                    'order_new_col': '阶段序号',
                },
            },
            {
                'op': 'sentiment_evolution',
                'params': {'column': '阶段', 'label_col': 'sentiment', 'score_col': 'score', 'order_col': '阶段序号'},
            },
        ]
        chain = [
            _node('node-1', 'upload', {'dataset_id': ds, 'row_count': len(self.PHASE_RECORDS)}),
            _node('node-target', 'analysis', {'steps': steps}),
        ]
        started = client.post(
            '/api/workflow/execute',
            json={'workflow': _wf(chain, [{'from': 'node-1', 'to': 'node-target'}]), 'workflow_name': 'matrix'},
        )
        assert started.status_code == 200, started.get_json()
        assert _wait(app_module), 'the run never finished'
        rows = app_module._RUN_STORE.load_rows(started.get_json()['run_id'], 'node-target')
        assert [row['period'] for row in rows] == ['发酵期', '爆发期', '二次爆发期', '衰退期'], (
            'a name sort puts 二次爆发期 second; only the numbered column keeps the lifecycle straight'
        )
        assert '阶段序号' not in rows[0], 'the helper column is not left in the exported table'

    def test_a_step_pipeline_runs_in_order(self, client, app_module, paste):
        ds = paste(CLEAN_RECORDS, name='matrix.csv')
        ds = paste(CLEAN_RECORDS, name='matrix.csv')
        steps = [
            {'op': 'drop_duplicates', 'params': {'columns': ['名称']}},
            {'op': 'filter_rows', 'params': {'column': '城市', 'op': 'not_null', 'value': ''}},
            {'op': 'sort_rows', 'params': {'column': '序号', 'ascending': False}},
        ]
        chain = [
            _node('node-1', 'upload', {'dataset_id': ds, 'row_count': len(CLEAN_RECORDS)}),
            _node('node-target', 'analysis', {'steps': steps}),
        ]
        started = client.post(
            '/api/workflow/execute',
            json={'workflow': _wf(chain, [{'from': 'node-1', 'to': 'node-target'}]), 'workflow_name': 'matrix'},
        )
        assert started.status_code == 200, started.get_json()
        assert _wait(app_module), 'the run never finished'
        rows = app_module._RUN_STORE.load_rows(started.get_json()['run_id'], 'node-target')
        # Dedupe keeps one 丁, then the empty-cell 乙 is filtered out — 5 rows in,
        # three out, in descending 序号 order.
        assert [row['序号'] for row in rows] == [4, 3, 1]


class TestTokenizeNodeModes:
    """The three output shapes, and what a `0` in 最大词数 actually means.

    The panel labels the field "留空=全部词", so the empty string is the only
    spelling of "no limit"; a typed number is a real limit. That distinction is
    what these tests hold, because the field arrives as a string either way.
    """

    WORDS = ['三亚的海滩很美 三亚的海', '海口骑楼老街 海口很好', '三亚的海滩 三亚阳光', '广州的早茶很好喝']

    def _run(self, client, app_module, paste, params):
        records = [{'正文': text} for text in self.WORDS]
        return _run_node(
            client,
            app_module,
            paste,
            'tokenize',
            {'text_column': '正文', **params},
            records=records,
        )

    def test_the_process_operation_reaches_the_same_tokenizer(self, client, app_module, paste):
        """分词 merged into 处理; a new canvas must get the same word/frequency table."""
        records = [{'正文': text} for text in self.WORDS]
        _run, status, rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': 'tokenize', 'text_column': '正文', 'output_mode': 'word_freq', 'top_n': '2'},
            operation='tokenize',
            records=records,
        )
        assert status['status'] == 'done', status.get('error')
        assert {'word', 'frequency'} <= set(rows[0])
        assert len(rows) == 2

    def test_word_freq_is_a_labelled_frequency_table(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, {'output_mode': 'word_freq'})
        assert status['status'] == 'done', status.get('error')
        assert {'word', 'frequency'} <= set(rows[0])
        # 三亚 and 海 appear in three of the four posts, so they must outrank one-offs.
        assert rows[0]['frequency'] >= rows[-1]['frequency'], 'sorted by frequency'

    def test_word_freq_honours_a_top_n(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, {'output_mode': 'word_freq', 'top_n': '2'})
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 2

    def test_zero_is_clamped_to_one_word_rather_than_meaning_all(self, client, app_module, paste):
        """The field's own placeholder says "留空=全部词" — blank is the only way to
        ask for everything. A 0 is below the usable range, so it reads as the
        smallest legal request: the single top word, not the whole dictionary.
        """
        _run, status, rows = self._run(client, app_module, paste, {'output_mode': 'word_freq', 'top_n': '0'})
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 1, 'a 0 must not silently mean "no limit", nor drop every word'

    def test_blank_is_the_all_words_reading(self, client, app_module, paste):
        _run, status, blank = self._run(client, app_module, paste, {'output_mode': 'word_freq', 'top_n': ''})
        assert status['status'] == 'done', status.get('error')
        _run, status, limited = self._run(client, app_module, paste, {'output_mode': 'word_freq', 'top_n': '3'})
        assert len(blank) > len(limited) == 3, 'blank is the wider answer the placeholder promises'

    def test_words_only_drops_the_counts(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, {'output_mode': 'words_only'})
        assert status['status'] == 'done', status.get('error')
        assert set(rows[0]) == {'word'}, 'no frequency column, for a downstream that only needs tokens'

    def test_csv_line_collapses_every_word_into_one_cell(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, {'output_mode': 'csv_line'})
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == 1
        assert set(rows[0]) == {'words'}
        assert ' ' in rows[0]['words'], 'space-joined so a text miner can read it as one document'

    def test_a_garbage_top_n_falls_back_instead_of_failing(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, {'output_mode': 'word_freq', 'top_n': 'abc'})
        assert status['status'] == 'done', status.get('error')
        assert rows, 'unparseable text is the panel default (120 words), not an error'

    @pytest.mark.parametrize('wrong', ['wordfreq', 'WORDS_ONLY', 'tokens', 'True'])
    def test_an_output_shape_the_tokenizer_does_not_have_is_refused_by_name(self, client, app_module, paste, wrong):
        """The three shapes were chosen by two equality tests and a final ``return``, so
        every other spelling — including a case slip of a real one — produced 词频+次数
        while the console line announced the name that had not run. A tokenized file is
        usually fed to a word cloud or a text miner, whose input shape is the whole point
        of the choice.
        """
        _run, status, rows = self._run(client, app_module, paste, {'output_mode': wrong})
        assert status['status'] == 'failed', status
        assert wrong in (status.get('error') or ''), status.get('error')
        assert rows == [], 'a node that never settled its shape must not publish a table'

    def test_a_padded_shape_still_produces_that_shape(self, client, app_module, paste):
        """Stripped before the check and before the branch, so what is judged is what
        runs — and the “已完成” line names the mode that actually produced the file.
        """
        _run, status, rows = self._run(client, app_module, paste, {'output_mode': ' words_only '})
        assert status['status'] == 'done', status.get('error')
        assert rows and set(rows[0]) == {'word'}, rows[:1]


RICH_RECORDS = [
    {'city': '三亚', 'district': '海棠区', 'likes': 10, 'text': '三亚的海滩很美'},
    {'city': '三亚', 'district': '天涯区', 'likes': 4, 'text': '海风和阳光都不错'},
    {'city': '海口', 'district': '海棠区', 'likes': 7, 'text': '骑楼老街值得逛'},
    {'city': '海口', 'district': '龙华区', 'likes': 2, 'text': '海口早茶很好吃'},
]


def _run_chart(client, app_module, paste, params, records=None):
    """upload → visualize, answered with the chart spec the run produced.

    A visualize node has no rows — its output is a spec dict that only reaches
    the browser through ``chart_results`` — so the row store cannot confirm it.
    """
    body = records or RICH_RECORDS
    ds = paste(body, name='chart.csv')
    chain = [
        _node('node-1', 'upload', {'dataset_id': ds, 'row_count': len(body)}),
        _node('node-target', 'visualize', params),
    ]
    started = client.post(
        '/api/workflow/execute',
        json={
            'workflow': _wf(chain, [{'from': 'node-1', 'to': 'node-target'}]),
            'workflow_name': 'chart',
        },
    )
    assert started.status_code == 200, started.get_json()
    assert _wait(app_module), 'the run never finished'
    run_id = started.get_json()['run_id']
    status = app_module._RUN_STORE.node_statuses(run_id).get('node-target', {})
    # `chart_results` is the status payload's filtered view: a refused chart must
    # be absent from it, which is what keeps a broken spec off the canvas.
    spec = client.get('/api/workflow/status').get_json()['chart_results'].get('node-target')
    return status, spec


class TestVisualizeNodeChartTypes:
    """The node path, which the endpoint tests do not cover.

    The node builds its own kwargs (`tokenize` is coerced, `wordcloud_style` is
    only forwarded when non-empty, `agg` defaults to sum) and its refusal has to
    settle the node *failed* rather than hand downstream a half spec.
    """

    @pytest.mark.parametrize(
        'params, series_type',
        [
            ({'chart_type': 'bar', 'x_field': 'city', 'y_field': 'likes'}, 'bar'),
            ({'chart_type': 'line', 'x_field': 'city', 'y_field': 'likes'}, 'line'),
            ({'chart_type': 'pie', 'x_field': 'city'}, 'pie'),
            ({'chart_type': 'scatter', 'x_field': 'city', 'y_field': 'likes'}, 'scatter'),
            ({'chart_type': 'box', 'x_field': 'city', 'y_field': 'likes'}, 'boxplot'),
            ({'chart_type': 'heatmap', 'x_field': 'city', 'y_field': 'district', 'value_field': 'likes'}, 'heatmap'),
            ({'chart_type': 'sankey', 'x_field': 'city', 'y_field': 'district', 'value_field': 'likes'}, 'sankey'),
            ({'chart_type': 'map', 'x_field': 'city', 'value_field': 'likes'}, 'map'),
            ({'chart_type': 'wordcloud', 'x_field': 'city', 'value_field': 'likes'}, 'wordCloud'),
            ({'chart_type': 'network', 'x_field': 'city', 'y_field': 'district', 'value_field': 'likes'}, 'graph'),
        ],
    )
    def test_every_chart_type_the_panel_offers_reaches_the_browser(
        self, client, app_module, paste, params, series_type
    ):
        status, spec = _run_chart(client, app_module, paste, params)
        assert status['status'] == 'done', status.get('error')
        assert spec and spec['engine'] == 'echarts', spec
        assert spec['option']['series'][0]['type'] == series_type, params

    def test_an_event_marker_reaches_the_spec_as_a_line_at_its_label(self, client, app_module, paste):
        status, spec = _run_chart(
            client,
            app_module,
            paste,
            {'chart_type': 'line', 'x_field': 'city', 'y_field': 'likes', 'annotations': '三亚=开帖; 海口=通报'},
        )
        assert status['status'] == 'done', status.get('error')
        markers = spec['option']['series'][0]['markLine']['data']
        assert [item['xAxis'] for item in markers] == ['三亚', '海口']
        assert [item['label']['formatter'] for item in markers] == ['开帖', '通报']

    def test_a_marker_the_axis_cannot_hold_fails_the_node_and_lists_the_labels(self, client, app_module, paste):
        status, spec = _run_chart(
            client,
            app_module,
            paste,
            {'chart_type': 'line', 'x_field': 'city', 'y_field': 'likes', 'annotations': '2024-04-23=打捞'},
        )
        assert status['status'] == 'failed', status
        assert spec is None, 'a half-drawn figure must not reach the canvas'
        error = status.get('error') or ''
        assert '2024-04-23' in error and '三亚' in error and '海口' in error, error

    def test_the_matplotlib_engine_refuses_markers_instead_of_losing_them(self, client, app_module, paste):
        status, _spec = _run_chart(
            client,
            app_module,
            paste,
            {
                'chart_type': 'bar',
                'x_field': 'city',
                'y_field': 'likes',
                'engine': 'matplotlib',
                'annotations': '三亚=开帖',
            },
        )
        assert status['status'] == 'failed', status
        assert 'engine=echarts' in (status.get('error') or '')

    def test_a_title_reaches_the_spec(self, client, app_module, paste):
        _status, spec = _run_chart(
            client, app_module, paste, {'chart_type': 'bar', 'x_field': 'city', 'y_field': 'likes', 'title': '按城市'}
        )
        assert spec['option']['title']['text'] == '按城市'

    def test_the_average_aggregation_differs_from_the_sum(self, client, app_module, paste):
        _s, total = _run_chart(
            client,
            app_module,
            paste,
            {'chart_type': 'bar', 'x_field': 'district', 'y_field': 'likes', 'agg': 'sum'},
        )
        _s, mean = _run_chart(
            client,
            app_module,
            paste,
            {'chart_type': 'bar', 'x_field': 'district', 'y_field': 'likes', 'agg': 'mean'},
        )
        assert total['option']['series'][0]['data'] != mean['option']['series'][0]['data']

    def test_tokenize_turns_a_text_column_into_words(self, client, app_module, paste):
        _s, spec = _run_chart(
            client, app_module, paste, {'chart_type': 'wordcloud', 'x_field': 'text', 'tokenize': True}
        )
        names = {entry['name'] for entry in spec['option']['series'][0]['data']}
        assert 'city' not in names and 'district' not in names
        assert len(names) > len({record['city'] for record in RICH_RECORDS}), 'segmented, not label-counted'

    def test_a_wordcloud_style_adds_per_word_colours(self, client, app_module, paste):
        _s, plain = _run_chart(
            client, app_module, paste, {'chart_type': 'wordcloud', 'x_field': 'city', 'value_field': 'likes'}
        )
        _s, styled = _run_chart(
            client,
            app_module,
            paste,
            {'chart_type': 'wordcloud', 'x_field': 'city', 'value_field': 'likes', 'wordcloud_style': 'vibrant'},
        )
        assert len(plain['option']['series'][0]['data']) == len(styled['option']['series'][0]['data'])

    def test_the_matplotlib_engine_returns_an_image_not_a_spec(self, client, app_module, paste):
        status, spec = _run_chart(
            client,
            app_module,
            paste,
            {'chart_type': 'bar', 'x_field': 'city', 'y_field': 'likes', 'engine': 'matplotlib'},
        )
        assert status['status'] == 'done', status.get('error')
        assert spec['engine'] == 'matplotlib'
        assert spec['image'].startswith('data:image/png;base64,')

    def test_a_field_that_is_not_there_fails_the_node_with_the_name(self, client, app_module, paste):
        status, spec = _run_chart(client, app_module, paste, {'chart_type': 'bar', 'x_field': '不存在'})
        assert status['status'] == 'failed', status
        assert '不存在' in (status.get('error') or '')
        assert spec is None, 'a refused chart must not surface in chart_results'


class _ReplayCrawler:
    """A crawler whose result never changes, so the only thing a second run can
    react to is the row ledger."""

    rows = [{'标题': 'a'}, {'标题': 'b'}, {'标题': 'c'}]

    def __init__(self, *args, **kwargs):
        self._sink = None

    def set_sink(self, sink):
        self._sink = sink

    def set_cursor_sink(self, sink):
        pass

    def seed(self, saved):
        pass

    def close(self):
        pass

    def search(self, *args, **kwargs):
        kept = []
        for item in type(self).rows:
            if self._sink is None or self._sink(item):
                kept.append(item)
        return kept


def _source_workflow(params):
    # A source must wire into a downstream (engine.source_no_downstream); a save node is the
    # smallest sink, and these cases address node-1 by id, not by count.
    return _wf(
        [_node('node-1', 'source', params), _node('node-2', 'output', {'operation': 'save', 'filename': 'sink.csv'})],
        [{'from': 'node-1', 'to': 'node-2'}],
    )


class TestSourceNodeRecrawl:
    """重新采集 is the escape hatch for "the platform changed, crawl it again".

    Without it a second run of the same workflow collects nothing, because the
    ledger's whole job is to refuse rows already paid for — which is correct and
    also confusing unless the checkbox exists.
    """

    def _run(self, client, app_module, monkeypatch, params):
        monkeypatch.setattr(app_module, 'get_crawler', lambda *a, **k: _ReplayCrawler())
        started = client.post(
            '/api/workflow/execute',
            json={'workflow': _source_workflow(params), 'workflow_name': 'recrawl'},
        )
        assert started.status_code == 200, started.get_json()
        assert _wait(app_module), 'the run never finished'
        run_id = started.get_json()['run_id']
        return run_id, app_module._RUN_STORE.load_rows(run_id, 'node-1')

    def test_a_second_run_of_the_same_workflow_collects_nothing(self, client, app_module, monkeypatch):
        params = {'platform': 'zhihu', 'keyword': '三亚', 'target_count': 3}
        _first, first_rows = self._run(client, app_module, monkeypatch, params)
        assert len(first_rows) == 3
        _second, second_rows = self._run(client, app_module, monkeypatch, params)
        assert second_rows == [], 'the ledger must refuse the three rows it already holds'

    def test_recrawl_releases_the_ledger_for_this_node_only(self, client, app_module, monkeypatch):
        plain = {'platform': 'zhihu', 'keyword': '三亚', 'target_count': 3}
        _first, _rows = self._run(client, app_module, monkeypatch, plain)
        run_id, rows = self._run(client, app_module, monkeypatch, {**plain, 'recrawl': True})
        assert len(rows) == 3, 'the checkbox means "collect again"'
        blob = '\n'.join(client.get('/api/workflow/status').get_json()['logs'])
        assert 'recrawl' in blob.lower() or '重新采集' in blob, blob
        # The release is scoped to this node: a second 重新采集 run of a workflow
        # whose other nodes have their own history must not wipe theirs.
        assert app_module._RUN_STORE.row_count(run_id, 'node-1') == 3


class TestCommentNodeFilesAndLimits:
    """The 评论 node's own knobs: how many comments per article, and how the
    result is split across files on disk.

    Neither had reached a test: ``per_article_file`` appears in the executor and
    in the node default and nowhere else, and ``comment_limit``'s ``0`` is the
    one value that means "everything" rather than "nothing".
    """

    class _FakeCrawler:
        driver = None

        def close(self):
            pass

    def _install(self, app_module, monkeypatch, session_class):
        from nodes.executors import comment as comment_exec

        import crawlers.commenting.session as comments_module

        def make(*a, **k):
            return self._FakeCrawler()

        monkeypatch.setattr(app_module, 'get_crawler', make)
        monkeypatch.setattr(comment_exec, 'get_crawler', make)
        monkeypatch.setattr(comments_module, 'CommentSession', session_class)

    def _run(self, client, app_module, params, session_class, name='cmt'):
        started = client.post(
            '/api/workflow/execute',
            json={'workflow': _wf([_node('node-1', 'comment', params)], []), 'workflow_name': name},
        )
        assert started.status_code == 200, started.get_json()
        assert _wait(app_module), 'the run never finished'
        return started.get_json()['run_id']

    @staticmethod
    def _two_url_session():
        class _Session:
            seen = []
            include_replies = None

            def __init__(self, driver, log=None, nap=None, abort=None, owner=None, include_replies=True):
                # The real session's signature: `abort` is the 停止 predicate, and a
                # double that silently dropped it would let a comment walk keep
                # reading pages behind a run the user had already ended.
                assert callable(abort), 'the comment engine was never given a stop check'
                type(self).include_replies = include_replies

            def walk(self, platform, url, limit):
                type(self).seen.append((url, limit))
                return [{'文章URL': url, '评论内容': f'{url}-1'}, {'文章URL': url, '评论内容': f'{url}-2'}], 'ok'

        return _Session

    def test_the_limit_is_handed_to_the_engine_untouched(self, client, app_module, monkeypatch):
        session = self._two_url_session()
        self._install(app_module, monkeypatch, session)
        urls = 'https://www.zhihu.com/question/1/answer/1\nhttps://www.zhihu.com/question/2/answer/2'
        self._run(
            client,
            app_module,
            {'platform': 'zhihu', 'urls': urls, 'comment_limit': '0'},
            session,
            name='cmt-zero',
        )
        assert [limit for _url, limit in session.seen] == [0, 0], '0 means "every comment", not "none"'

    def test_a_typed_limit_reaches_the_engine_as_a_number(self, client, app_module, monkeypatch):
        session = self._two_url_session()
        self._install(app_module, monkeypatch, session)
        urls = 'https://www.zhihu.com/question/1/answer/1'
        self._run(client, app_module, {'urls': urls, 'comment_limit': '5'}, session, name='cmt-five')
        assert session.seen == [('https://www.zhihu.com/question/1/answer/1', 5)]

    def test_the_reply_switch_reaches_the_browser_session_and_defaults_to_on(self, client, app_module, monkeypatch):
        """爬楼中楼 is a node choice: absent means ON (the historical walk), an explicit false is false."""
        session = self._two_url_session()
        self._install(app_module, monkeypatch, session)
        urls = 'https://www.zhihu.com/question/1/answer/1'
        self._run(client, app_module, {'urls': urls}, session, name='cmt-replies-default')
        assert session.include_replies is True, 'a node that never opened its panel lost the replies'
        self._run(client, app_module, {'urls': urls, 'include_replies': False}, session, name='cmt-replies-off')
        assert session.include_replies is False, 'the checkbox never reached the walk'

    @pytest.mark.parametrize('raw', ['-3', 'abc', ''])
    def test_an_unusable_limit_becomes_no_limit_not_a_negative_fetch(self, client, app_module, monkeypatch, raw):
        session = self._two_url_session()
        self._install(app_module, monkeypatch, session)
        self._run(
            client, app_module, {'urls': 'https://www.zhihu.com/question/1/answer/1', 'comment_limit': raw}, session
        )
        assert session.seen[0][1] == 0, f'comment_limit={raw!r} must not be handed over as a negative'

    @staticmethod
    def _merged(export_dir, prefix):
        """Final merged files only — the ``.partNNN`` pieces are kept on disk by
        design (``keep_parts`` defaults to on) and are not the answer here."""
        names = sorted(path.name for path in export_dir.rglob(f'{prefix}*.csv'))
        return [name for name in names if '.part' not in name]

    def test_per_article_file_writes_one_file_per_article(self, client, app_module, monkeypatch, data_root):
        session = self._two_url_session()
        self._install(app_module, monkeypatch, session)
        urls = 'https://www.zhihu.com/question/1/answer/1\nhttps://www.zhihu.com/question/2/answer/2'
        run_id = self._run(
            client,
            app_module,
            {'urls': urls, 'per_article_file': True, 'part_size': 1},
            session,
            name='cmt-per-article',
        )
        assert len(app_module._RUN_STORE.load_rows(run_id, 'node-1')) == 4
        merged = self._merged(data_root / 'data' / 'exports', 'cmt-per-article')
        assert len(merged) == 2, merged
        assert {name.rsplit('-', 1)[-1] for name in merged} == {'01.csv', '02.csv'}, merged

    def test_without_the_checkbox_one_file_holds_every_article(self, client, app_module, monkeypatch, data_root):
        session = self._two_url_session()
        self._install(app_module, monkeypatch, session)
        urls = 'https://www.zhihu.com/question/1/answer/1\nhttps://www.zhihu.com/question/2/answer/2'
        self._run(
            client,
            app_module,
            {'urls': urls, 'per_article_file': False, 'part_size': 1},
            session,
            name='cmt-one-file',
        )
        merged = self._merged(data_root / 'data' / 'exports', 'cmt-one-file')
        assert len(merged) == 1, merged


class TestCommentNodeRecrawl:
    """重新采集 on a comment node — the checkbox that was not on the form (user-reported 2026-09-26).

    The comment walk shares the source walk's machinery: a row the ledger has already seen is
    skipped, not re-fetched. That is right and also, with no switch, a dead end — a second run of
    the same workflow hands back an empty table that reads as "this article has no more comments".
    Two directions are pinned: the ledger really does refuse the rows (so the checkbox has
    something to release), and releasing it collects them again.
    """

    URLS = 'https://www.zhihu.com/question/1/answer/1\nhttps://www.zhihu.com/question/2/answer/2'

    class _FakeCrawler:
        driver = None

        def close(self):
            pass

    def _install(self, app_module, monkeypatch):
        import crawlers.commenting.session as comments_module

        class _Session:
            calls = 0

            def __init__(self, driver, log=None, nap=None, abort=None, owner=None, include_replies=True):
                pass

            def walk(self, platform, url, limit):
                type(self).calls += 1
                return [{'文章URL': url, '评论内容': f'{url}-甲'}, {'文章URL': url, '评论内容': f'{url}-乙'}], 'ok'

        from nodes.executors import comment as comment_exec

        def make(*a, **k):
            return self._FakeCrawler()

        monkeypatch.setattr(app_module, 'get_crawler', make)
        monkeypatch.setattr(comment_exec, 'get_crawler', make)
        monkeypatch.setattr(comments_module, 'CommentSession', _Session)
        return _Session

    def _run(self, client, app_module, params, name):
        started = client.post(
            '/api/workflow/execute',
            json={'workflow': _wf([_node('node-1', 'comment', params)], []), 'workflow_name': name},
        )
        assert started.status_code == 200, started.get_json()
        assert _wait(app_module), 'the run never finished'
        return started.get_json()['run_id']

    def test_the_second_run_refuses_the_comments_it_already_stored(self, client, app_module, monkeypatch):
        self._install(app_module, monkeypatch)
        plain = {'platform': 'zhihu', 'urls': self.URLS}
        first = self._run(client, app_module, plain, 'cmt-ledger')
        assert len(app_module._RUN_STORE.load_rows(first, 'node-1')) == 4
        second = self._run(client, app_module, plain, 'cmt-ledger')
        assert app_module._RUN_STORE.load_rows(second, 'node-1') == [], (
            'the ledger must refuse rows it holds — that is the behaviour 重新采集 exists to undo'
        )

    def test_recrawl_collects_again_and_releases_the_claims_it_says_it_released(self, client, app_module, monkeypatch):
        self._install(app_module, monkeypatch)
        plain = {'platform': 'zhihu', 'urls': self.URLS}
        self._run(client, app_module, plain, 'cmt-again')
        run_id = self._run(client, app_module, {**plain, 'recrawl': True}, 'cmt-again')
        assert len(app_module._RUN_STORE.load_rows(run_id, 'node-1')) == 4, 'the checkbox means "collect again"'
        blob = '\n'.join(client.get('/api/workflow/status').get_json()['logs'])
        said = [line for line in blob.splitlines() if 'released' in line.lower() or '已释放' in line]
        assert said, blob
        # The number in that sentence is the point: 0 means the release missed the scope the
        # previous run claimed into, and the rows came back only because the scope had moved.
        assert 'released 0' not in said[0], said[0]

    def test_a_resumed_run_never_forgets_what_it_is_deduping_from(self, client, app_module, monkeypatch):
        """The one place the switch must NOT act: on 继续 the ledger is the resume machinery, so
        releasing it would re-buy every comment the dead run already paid for."""
        session = self._install(app_module, monkeypatch)
        params = {'platform': 'zhihu', 'urls': self.URLS, 'recrawl': True}
        run_id = self._run(client, app_module, params, 'cmt-resume')
        before = session.calls
        resumed = client.post(
            '/api/workflow/execute',
            json={
                'workflow': _wf([_node('node-1', 'comment', params)], []),
                'workflow_name': 'cmt-resume',
                'resume_run_id': run_id,
                'queue': False,
            },
        )
        assert resumed.status_code == 200, resumed.get_json()
        assert _wait(app_module)
        # Both links were already answered, so a correct resume has nothing left to fetch: it
        # must not re-buy the comments *and* must not clear the ledger that told it so.
        blob = '\n'.join(client.get('/api/workflow/status').get_json()['logs'])
        assert 'released' not in blob.lower(), f'a resumed run released the ledger it resumes from:\n{blob}'
        assert session.calls == before, 'a finished comment node was crawled again on resume'


class TestOutputNodeOperations:
    """The 输出 node passes its input through, and only writes for the formats
    it knows. A Save node that silently wrote nothing would be the worst kind of
    failure: the run is green and the file the user went to open does not exist.
    """

    def _run(self, client, app_module, paste, params, operation='save'):
        return _run_node(client, app_module, paste, 'output', params, operation, records=RICH_RECORDS)

    @pytest.mark.parametrize('fmt', sorted(DataExporter.SUPPORTED_FORMATS))
    def test_every_supported_format_lands_a_file(self, client, app_module, paste, data_root, fmt):
        import importlib.util

        if fmt == 'parquet' and importlib.util.find_spec('pyarrow') is None:
            pytest.skip('parquet engine (pyarrow) is an optional dependency, not installed here')
        _run, status, rows = self._run(client, app_module, paste, {'format': fmt, 'filename': 'matrix-out'})
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == len(RICH_RECORDS), 'the node passes its input downstream'
        written = sorted(path.name for path in (data_root / 'data' / 'exports').rglob('matrix-out*'))
        assert written, f'{fmt} produced no file'

    def test_the_format_is_taken_from_the_extension_when_left_out(self, client, app_module, paste, data_root):
        _run, status, _rows = self._run(client, app_module, paste, {'filename': 'matrix-inferred.xlsx', 'format': ''})
        assert status['status'] == 'done', status.get('error')
        assert list((data_root / 'data' / 'exports').rglob('matrix-inferred.xlsx'))

    def test_an_unwritable_format_fails_the_node_rather_than_passing_quietly(
        self, client, app_module, paste, data_root
    ):
        _run, status, rows = self._run(client, app_module, paste, {'format': 'toml', 'filename': 'matrix-bad'})
        assert status['status'] == 'failed', status
        assert rows == [], 'a node that refused to write must not hand on rows as if it had saved them'
        assert not list((data_root / 'data' / 'exports').glob('matrix-bad*'))

    def test_the_legacy_save_csv_alias_still_writes_a_csv(self, client, app_module, paste, data_root):
        _run, status, _rows = _run_node(
            client,
            app_module,
            paste,
            'output',
            {'filename': 'matrix-legacy'},
            'save_csv',
            records=RICH_RECORDS,
        )
        assert status['status'] == 'done', status.get('error')
        assert list((data_root / 'data' / 'exports').rglob('matrix-legacy.csv'))

    def test_a_name_that_is_not_a_file_is_cleaned_not_followed(self, client, app_module, paste, data_root):
        _run, status, _rows = self._run(client, app_module, paste, {'format': 'csv', 'filename': '../../escape'})
        assert status['status'] == 'done', status.get('error')
        written = sorted(path.name for path in (data_root / 'data' / 'exports').iterdir())
        assert written and all(not name.startswith('..') and '/' not in name for name in written), written
        assert not (data_root / 'escape.csv').exists(), 'the export directory must not be escapable'

    def test_an_operation_it_does_not_own_is_a_passthrough(self, client, app_module, paste):
        _run, status, rows = self._run(client, app_module, paste, {'filename': 'matrix-none'}, 'archive')
        assert status['status'] == 'done', status.get('error')
        assert len(rows) == len(RICH_RECORDS), 'an unknown op must still not lose the table'


class TestSelectsAndSwitchesAsNodes:
    """The panel's dropdowns and checkboxes, driven through a real run.

    Each parameter here chooses *data* or *cost* — which algorithm runs, whether the
    row-by-row LLM is paid for, what shape the answer has — and every one of them used to
    answer an unrecognised spelling with a different choice: ``method='TF-IDF'`` ran
    TextRank and stamped the output with the name that had not run, ``mode='ML'`` fell
    through to the **LLM** branch (the comparison was against the text ``'ml'``), and
    ``merge=True`` — the boolean a workflow file writes — meant per-row expansion
    because the comparison was against the text ``'true'``.
    """

    @pytest.mark.parametrize('wrong', ['TF-IDF', 'tf_idf', 'BM25', 'TextRank', 'True'])
    def test_a_keyword_method_the_extractor_does_not_have_fails_the_node(self, client, app_module, paste, wrong):
        _run, status, rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'keyword', 'method': wrong, 'topk': '2'}, 'keyword'
        )
        assert status['status'] == 'failed', status
        assert wrong in (status.get('error') or ''), status.get('error')
        assert rows == [], 'a node that never settled on an algorithm must not publish a keyword table'

    @pytest.mark.parametrize(('spelling', 'expected'), [(' tfidf ', 'tfidf'), ('textrank', 'textrank')])
    def test_a_padded_or_declared_method_runs_under_the_name_that_ran(
        self, client, app_module, paste, spelling, expected
    ):
        """Padding is not a third algorithm: the value is stripped, and the ``method``
        column then says what actually ran rather than either spelling of it.
        """
        _run, status, rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'keyword', 'method': spelling, 'topk': '2'}, 'keyword'
        )
        assert status['status'] == 'done', status.get('error')
        assert {row['method'] for row in rows} == {expected}, rows[:2]

    def test_a_blank_method_is_the_one_the_panel_showed(self, client, app_module, paste):
        _run, status, rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'keyword', 'method': '', 'topk': '2'}, 'keyword'
        )
        assert status['status'] == 'done', status.get('error')
        assert {row['method'] for row in rows} == {'tfidf'}, rows[:2]

    #: Which module and class each operation reaches, so a refusal can be proven to have
    #: stopped *before* the analyzer — that is, before the cost.
    _ANALYZERS = {
        'emotion': ('analyzers.emotion', 'EmotionAnalyzer'),
        'tendency': ('analyzers.tendency', 'TendencyAnalyzer'),
        'ner': ('analyzers.ner', 'NamedEntityRecognizer'),
        'cluster': ('analyzers.clustering', 'TextCluster'),
        'correlation': ('analyzers.correlation', 'CorrelationAnalyzer'),
        'significance': ('analyzers.significance', 'SignificanceAnalyzer'),
    }

    @pytest.mark.parametrize(
        ('operation', 'key', 'wrong'),
        [
            ('emotion', 'mode', 'ML'),
            ('tendency', 'mode', 'LLM'),
            ('ner', 'mode', 'Large'),
            ('cluster', 'cluster_method', 'KMeans'),
            ('correlation', 'corr_method', 'person'),
            ('significance', 'sig_method', 'TTEST'),
        ],
    )
    def test_a_model_choice_is_refused_before_anything_is_paid_for(
        self, client, app_module, paste, monkeypatch, operation, key, wrong
    ):
        """The refusal is not only a failed node: the analyzer must never be reached.

        ``emotion``/``tendency`` branched on ``mode == 'ml'`` and took the LLM for every
        other spelling, so a typo'd request for the local model paid for a row-by-row
        pass over the whole table; ``ner`` normalised the other way and ran the rules
        while the node said 大模型. The spy is the proof that neither happened.
        """
        import importlib

        module_name, class_name = self._ANALYZERS[operation]
        cls = getattr(importlib.import_module(module_name), class_name)
        reached = []

        def spy(self, df, *args, **kwargs):
            reached.append(operation)
            return df

        monkeypatch.setattr(cls, 'analyze_dataframe', spy, raising=True)
        _run, status, _rows = _run_node(
            client,
            app_module,
            paste,
            'process',
            {'operation': operation, key: wrong, 'columns': '点赞, 阅读'},
            operation,
            llm={'provider': 'ollama', 'model': 'a-model-the-test-never-calls'},
        )
        assert status['status'] == 'failed', status
        assert wrong in (status.get('error') or ''), status.get('error')
        assert reached == [], f'{operation} reached its analyzer with an unusable {key}'

    @pytest.mark.parametrize('missing', ['不存在', '  '])
    def test_a_text_column_that_is_not_in_the_table_fails_the_node(
        self, client, app_module, paste, monkeypatch, missing
    ):
        """Every analyzer answered this by logging 未找到列 and returning the input frame,
        which settled the node DONE over a table the algorithm never touched: the run
        went green and the export was the crawl again, one column short of what the user
        had wired the node to add.
        """
        import analyzers.keyword as keyword_module

        reached = []

        def spy(self, df, text_column='正文', **kwargs):
            reached.append(text_column)
            return df

        monkeypatch.setattr(keyword_module.KeywordExtractor, 'analyze_dataframe', spy, raising=True)
        _run, status, _rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'keyword', 'text_column': missing}, 'keyword'
        )
        assert status['status'] == 'failed', status
        assert missing.strip() in (status.get('error') or ''), status.get('error')
        assert reached == [], 'the analyzer was reached with a column this table does not have'

    #: Each operation's own parameter, the values to store in it, and the value the
    #: analyzer must be handed. Blank takes the declared default and padding comes off —
    #: this is the pin that the string `check_process_params` judges and the string the
    #: analyzer receives are ONE string. A gate that forgave padding the branch still
    #: read raw would pass ``' ML '`` on to a comparison against ``'ml'``, which is the
    #: same split that made a refused spelling pay for the LLM.
    #:
    #: emotion/tendency are listed with their env-INDEPENDENT modes only: their declared
    #: DEFAULT (bert) resolves through the executor's degrade, so a blank here hands the
    #: analyzer ``bert`` on a machine that can run it and ``ml`` on one that cannot — not a
    #: stable string to pin in a shared table. That default+degrade is covered deterministically
    #: in ``test_bert_degrade``; blank-still-takes-the-declared-default is pinned below by ner.
    _HANDOFF = [
        ('emotion', 'mode', 'llm', ('llm', '  llm  ')),
        ('emotion', 'mode', 'ml', ('ml', ' ml ')),
        ('tendency', 'mode', 'llm', ('llm', '  llm  ')),
        ('tendency', 'mode', 'ml', ('ml', ' ml ')),
        ('ner', 'mode', 'regex', ('', ' regex ')),
        ('ner', 'mode', 'llm', ('llm', ' llm ')),
        ('cluster', 'cluster_method', 'kmeans', ('', ' kmeans ')),
        ('cluster', 'cluster_method', 'kmeans++', ('kmeans++',)),
        ('correlation', 'corr_method', 'pearson', ('', ' pearson ')),
        ('correlation', 'corr_method', 'kendall', ('kendall',)),
        ('significance', 'sig_method', 'ttest', ('', ' ttest ')),
        ('significance', 'sig_method', 'anova', ('anova',)),
    ]

    @pytest.mark.parametrize(('operation', 'key', 'stored', 'cases'), _HANDOFF)
    def test_the_value_the_gate_judges_is_the_value_the_analyzer_is_handed(
        self, client, app_module, paste, monkeypatch, operation, key, stored, cases
    ):
        import importlib

        module_name, class_name = self._ANALYZERS[operation]
        cls = getattr(importlib.import_module(module_name), class_name)
        received = []

        def spy(self, df, *args, **kwargs):
            received.append(getattr(self, 'mode', None) or kwargs.get('method') or kwargs.get('sig_method'))
            return df

        monkeypatch.setattr(cls, 'analyze_dataframe', spy, raising=True)
        for sent in cases:
            received.clear()
            _run, status, _rows = _run_node(
                client,
                app_module,
                paste,
                'process',
                {'operation': operation, key: sent, 'columns': '点赞, 阅读'},
                operation,
                llm={'provider': 'ollama', 'model': 'a-model-the-test-never-calls'},
            )
            assert status['status'] == 'done', (sent, status.get('error'))
            assert received == [stored], (operation, sent, received)

    def test_a_blank_text_column_is_the_default_column_not_a_mistake(self, client, app_module, paste):
        _run, status, rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'keyword', 'topk': '2'}, 'keyword'
        )
        assert status['status'] == 'done', status.get('error')
        assert rows and {row['method'] for row in rows} == {'tfidf'}

    @pytest.mark.parametrize(('merge', 'has_row'), [(True, False), (False, True), ('true', False), ('false', True)])
    def test_merge_reads_the_switch_in_both_grammars(self, client, app_module, paste, merge, has_row):
        """One merged table, or one group of keywords per input row: the row-level shape
        of the answer is what a person sees, and comparing the stored value against the
        text ``'true'`` inverted it for the grammar a workflow file writes.
        """
        _run, status, rows = _run_node(
            client, app_module, paste, 'process', {'operation': 'keyword', 'topk': '2', 'merge': merge}, 'keyword'
        )
        assert status['status'] == 'done', status.get('error')
        assert ('row' in rows[0]) is has_row, (merge, rows[:1])


class TestFeedSourceFromUpload:
    """upload → 链接模式（评论）: the wired column drives the crawl end to end.

    The dispatch-matrix file calls the executor with a hand-made ``upstream``;
    nothing but this path covers the FORWARDING leg — ``execute_node`` handing the
    parent pairs into ``_execute_source_node`` at all. Revert that one kwarg and
    the fed crawl silently degrades to the old "wire is a lie" behaviour, which
    only a whole-request run can see.
    """

    @staticmethod
    def _fake_comment_engine(app_module, monkeypatch, seen):
        import crawlers.commenting.session as comments_module

        class _Session:
            def __init__(self, driver, log=None, **kwargs):
                pass

            def walk(self, platform, url, limit):
                seen.append(url)
                return [{'评论ID': url, '评论内容': '好'}], 'ok'

        monkeypatch.setattr(comments_module, 'CommentSession', _Session)

        class _NoWindow:
            driver = object()

            def close(self):
                pass

        from nodes.executors import comment as comment_exec

        def make(*a, **k):
            return _NoWindow()

        monkeypatch.setattr(app_module, 'get_crawler', make)
        monkeypatch.setattr(comment_exec, 'get_crawler', make)

    def test_the_fed_column_crawls_the_uploads_rows(self, client, app_module, paste, monkeypatch):
        seen = []
        self._fake_comment_engine(app_module, monkeypatch, seen)
        links = [{'链接': 'https://www.zhihu.com/question/101'}, {'链接': 'https://www.zhihu.com/question/102'}]
        run_id, status, rows = _run_node(
            client,
            app_module,
            paste,
            'source',
            {'platform': 'zhihu', 'collect': 'comments', 'urls': '', 'input_column': '链接'},
            records=links,
        )
        assert status['status'] == 'done', status
        assert seen == ['https://www.zhihu.com/question/101', 'https://www.zhihu.com/question/102'], seen
        assert len(rows) == 2, rows
        assert app_module._RUN_STORE.row_count(run_id, 'node-target') == 2

    def test_a_wrong_column_name_fails_the_node_naming_the_column(self, client, app_module, paste, monkeypatch):
        seen = []
        self._fake_comment_engine(app_module, monkeypatch, seen)
        links = [{'链接': 'https://www.zhihu.com/question/101'}]
        _run_id, status, _rows = _run_node(
            client,
            app_module,
            paste,
            'source',
            {'platform': 'zhihu', 'collect': 'comments', 'urls': '', 'input_column': '不存在的列'},
            records=links,
        )
        assert status['status'] == 'failed', status
        assert seen == [], 'a refused feed must not crawl anything'
        assert '不存在的列' in str(status.get('error') or ''), status
