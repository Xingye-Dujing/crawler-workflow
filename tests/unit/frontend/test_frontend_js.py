"""Behaviour tests for the REAL frontend JS, run through node (no npm).

The run gate is the server's (`/api/workflow/validate`); this file drives the browser surfaces that
remain product logic: the settings panels (`openSettings`), the analysis/diagnostics badge, link
routing (`urlPlatform`), platform switches (`selectSourcePlatform`), the "needs a model" parity and
the workflow-file verdict. Each harness loads the untouched file from backend/static/js and prints
what it computed; this module asserts on that.

Requirements: plain `node` on PATH (already needed for the canvas harness).
"""

import json
import re
import shutil
from pathlib import Path

import pytest
from core.refs import platform_for
from node_runner import run_node

from services.biblio.schema import DEFAULTS as BIBLIO_DEFAULTS

pytestmark = [pytest.mark.unit, pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')]

REPO = Path(__file__).resolve().parents[3]
JS_DIR = REPO / 'backend' / 'static' / 'js'
HARNESS = Path(__file__).resolve().parents[2] / 'frontend' / 'harness_validate.mjs'


def _run_validate(tmp_path: Path, scenarios: list, matrix: Path | None = None) -> dict:
    sc_path = tmp_path / 'scenarios.json'
    sc_path.write_text(json.dumps(scenarios, ensure_ascii=False), encoding='utf-8')
    args = [str(HARNESS), str(JS_DIR / 'workflow.js'), str(sc_path)]
    if matrix is not None:
        args.append(str(matrix))
    proc = run_node(*args)
    assert proc.returncode == 0, f'harness failed: {proc.stderr}'
    return json.loads(proc.stdout)


def _node(nid, ntype, params, title='t'):
    return {'id': nid, 'type': ntype, 'title': title, 'params': params}


#: Parameters that SELECT which panel is drawn. Poisoning one of these would test
#: a different panel, so the hostile batch leaves them alone.
_PANEL_SELECTORS = frozenset(
    {
        'operation',
        'platform',
        'collect',
        'mode',
        'method',
        'how',
        'bins',
        'chart_type',
        'engine',
        # The bibliometrics node is almost entirely selects; poisoning one would only
        # prove that a value the panel never writes is escaped.
        'entity_type',
        'selection',
        'link_measure',
        'pruning',
        'pruning_scope',
        'pathfinder_r',
        'label_method',
        'output_shape',
        'basemap_dataset_id',
    }
)

#: Every panel this file renders, as (scenario id, node type, params).
_PANELS = [
    ('panel_zhihu_comments', 'source', {'platform': 'zhihu', 'collect': 'comments', 'urls': ''}),
    ('panel_zhihu_fed', 'source', {'platform': 'zhihu', 'collect': 'comments', 'urls': 'x', 'input_column': '链接'}),
    (
        'panel_weibo_comments',
        'source',
        {'platform': 'weibo', 'collect': 'comments', 'urls': 'https://weibo.com/1/a'},
    ),
    ('panel_xhs_comments', 'source', {'platform': 'xiaohongshu', 'collect': 'comments', 'urls': ''}),
    (
        'panel_wechat_stale',
        'source',
        {'platform': 'wechat', 'collect': 'comments', 'urls': 'https://mp.weixin.qq.com/s/x'},
    ),
    ('panel_zhihu_posts', 'source', {'platform': 'zhihu', 'collect': 'posts', 'keyword': 'k'}),
    ('panel_xhs_posts_titles', 'source', {'platform': 'xiaohongshu', 'collect': 'posts_titles', 'keyword': 'k'}),
    (
        'panel_xhs_posts_body',
        'source',
        {'platform': 'xiaohongshu', 'collect': 'posts_body', 'urls': 'https://www.xiaohongshu.com/explore/abc'},
    ),
    ('panel_weibo_posts', 'source', {'platform': 'weibo', 'collect': 'posts', 'keyword': 'k'}),
    ('panel_legacy_comment', 'comment', {'urls': ''}),
    # Schema-form types: the generic renderer draws these from the manifest alone, so a field
    # here means the catalogue's label/widget/default reached the panel with no per-type branch.
    ('panel_name', 'name', {'workflow_name': '调研', 'layout_order': '2'}),
    ('panel_compile', 'compile', {}),
    # A saved canvas may carry a type the catalogue no longer serves: the panel must SAY that,
    # not paint an empty form that reads as "this node has no options".
    ('panel_unknown_type', 'moonbase', {}),
    # Analysis ops: the panel is the only place these params are set,
    # so a field missing here is a parameter the user cannot reach.
    ('panel_drop_null', 'analysis', {'operation': 'drop_null', 'columns': 'a, b'}),
    ('panel_fill_null', 'analysis', {'operation': 'fill_null', 'columns': 'a', 'value': '0'}),
    ('panel_bin_column', 'analysis', {'operation': 'bin_column', 'column': 'score', 'bins': '0, 60, 100'}),
    # Process ops: same rule — a parameter the backend reads must
    # have a field here, or it is unreachable.
    ('panel_ner_default', 'process', {'operation': 'ner'}),
    ('panel_ner_llm', 'process', {'operation': 'ner', 'mode': 'llm', 'entity_types': 'PERSON,DATE'}),
    ('panel_emotion_default', 'process', {'operation': 'emotion'}),
    ('panel_emotion_ml', 'process', {'operation': 'emotion', 'mode': 'ml'}),
    ('panel_emotion_bert', 'process', {'operation': 'emotion', 'mode': 'bert'}),
    ('panel_tendency_default', 'process', {'operation': 'tendency'}),
    ('panel_tendency_bert', 'process', {'operation': 'tendency', 'mode': 'bert'}),
    ('panel_tendency_ml', 'process', {'operation': 'tendency', 'mode': 'ml'}),
    ('panel_tendency_bert', 'process', {'operation': 'tendency', 'mode': 'bert'}),
    ('panel_keyword', 'process', {'operation': 'keyword', 'topk': '5'}),
    # The remaining text-bearing panels: each owns at least one field the escaping
    # below is asserted over, and each was written by a different hand.
    ('panel_tokenize', 'tokenize', {'text_column': '正文', 'top_n': '20'}),
    ('panel_visualize_bar', 'visualize', {'chart_type': 'bar', 'x_field': '标题', 'y_field': '点赞', 'title': '统计'}),
    (
        'panel_visualize_model_agreement',
        'visualize',
        {'chart_type': 'model_agreement', 'agreement_label_field': 'emotion'},
    ),
    ('panel_visualize_wordcloud', 'visualize', {'chart_type': 'wordcloud', 'value_field': '权重'}),
    ('panel_visualize_scatter', 'visualize', {'chart_type': 'scatter', 'x_field': '甲', 'y_field': '乙'}),
    ('panel_visualize_heatmap', 'visualize', {'chart_type': 'heatmap', 'x_field': '平台', 'y_field': '阶段'}),
    (
        'panel_visualize_stack',
        'visualize',
        {'chart_type': 'stack_pct', 'x_field': '阶段', 'stack_fields': '积极占比,中性占比'},
    ),
    ('panel_visualize_dual', 'visualize', {'chart_type': 'dual_line', 'x_field': '日期', 'y2_field': '强度'}),
    ('panel_visualize_unknown', 'visualize', {'chart_type': 'moonbase'}),
    ('panel_visualize_biblio', 'visualize', {'chart_type': 'knowledge_graph'}),
    ('panel_output_csv', 'output', {'operation': 'save_csv', 'filename': 'export.csv', 'text_column': '正文'}),
    ('panel_output_stamped', 'output', {'operation': 'save', 'filename': 'stamped.csv', 'filename_timestamp': True}),
    (
        'panel_output_ranged',
        'output',
        {'operation': 'save', 'filename': 'ranged.csv', 'filename_time_range': True},
    ),
    ('panel_sentiment_default', 'process', {'operation': 'sentiment'}),
    ('panel_sentiment_snownlp', 'process', {'operation': 'sentiment', 'mode': 'snownlp'}),
    ('panel_sentiment_bert', 'process', {'operation': 'sentiment', 'mode': 'bert'}),
    ('panel_sentiment_llm', 'process', {'operation': 'sentiment', 'mode': 'llm'}),
    # The bibliometrics node carries forty-odd parameters and this panel is the only place
    # a researcher can set any of them, so it is the highest-value reachability surface here.
    (
        'panel_biblio_keyword',
        'biblio',
        {
            'entity_type': 'keyword',
            'output_shape': 'nodes',
            'year_column': '年份',
            'pruning': 'pathfinder',
            'pathfinder_r': '2',
            'pathfinder_lmax': 3,
            'pathfinder_dmax': 0.8,
            'cluster_labels': '#0 = 甲组',
        },
    ),
    (
        'panel_biblio_dual_map',
        'biblio',
        {'entity_type': 'journal', 'output_shape': 'dual_map', 'basemap_dataset_id': 'ds-1'},
    ),
]

#: One quote is enough to leave an attribute; the rest proves the payload landed.
HOSTILE = '"><img src=x onerror=alert(1)>'


def _poison(params: dict) -> dict:
    """The same panel, with a markup breakout attempt in every free-text field."""
    return {
        key: (HOSTILE if isinstance(value, str) and value and key not in _PANEL_SELECTORS else value)
        for key, value in params.items()
    }


@pytest.fixture(scope='module')
def results(tmp_path_factory, capabilities_matrix):
    tmp = tmp_path_factory.mktemp('js-validate')
    scenarios = [
        # ── settings-panel renders (node = openSettings target, HTML captured) ──
        {
            'id': 'panel_output_pdf_gate',
            'node': _node('n1', 'output', {'operation': 'save', 'filename': 'x.csv'}),
            'extraNodes': [_node('viz', 'visualize', {'chart_type': 'bar', 'x_field': 'a'})],
            'connections': [{'from': 'viz', 'to': 'n1'}],
        },
        {
            'id': 'panel_output_no_gate',
            'node': _node('n1', 'output', {'operation': 'save', 'filename': 'x.csv'}),
            'extraNodes': [_node('proc', 'process', {'operation': 'clean'})],
            'connections': [{'from': 'proc', 'to': 'n1'}],
        },
        # ── settings-panel renders (node = openSettings target, HTML captured) ──
        *({'id': pid, 'node': _node('n1', ntype, params)} for pid, ntype, params in _PANELS),
        # A save node's "append the crawled time range" checkbox appears ONLY when an upstream
        # collection node actually set a start AND end. These two carry such a source, so the
        # checkbox is offered; panel_output_csv above has no upstream and is the negative case.
        {
            'id': 'panel_output_windowed',
            'node': _node('n1', 'output', {'operation': 'save', 'filename': 'win.csv'}),
            'extraNodes': [
                _node(
                    'src',
                    'source',
                    {'platform': 'weibo', 'keyword': 'k', 'start_time': '2026-01-01', 'end_time': '2026-03-01'},
                )
            ],
            'connections': [{'from': 'src', 'to': 'n1'}],
        },
        {
            'id': 'panel_output_windowed_ranged',
            'node': _node('n1', 'output', {'operation': 'save', 'filename': 'ranged.csv', 'filename_time_range': True}),
            'extraNodes': [
                _node(
                    'src',
                    'source',
                    {'platform': 'weibo', 'keyword': 'k', 'start_time': '2026-01-01', 'end_time': '2026-03-01'},
                )
            ],
            'connections': [{'from': 'src', 'to': 'n1'}],
        },
        # …and the same panels again with a hostile value in every text field, which
        # is how the escaping rule below is asserted per panel rather than per guess.
        *({'id': 'hostile_' + pid, 'node': _node('n1', ntype, _poison(params))} for pid, ntype, params in _PANELS),
        # One problem, one mechanical repair: a stored chart type the catalogue no longer serves
        # is reset to the manifest's default by the button the panel renders for it.
        {
            'id': 'panel_fix_unknown_chart',
            'node': _node('n1', 'visualize', {'chart_type': 'moonbase'}),
            'validation': {
                'messages': [],
                'perNode': {},
                'entries': [
                    {
                        'id': 'n1',
                        'code': 'engine.chart_unknown',
                        'message': 'Node n1: "moonbase" is not a chart type this build serves',
                        'severity': 'error',
                        'param': 'chart_type',
                        'fix': {'set': {'chart_type': 'bar'}},
                    }
                ],
            },
            'applyFix': {'index': 0},
        },
    ]
    return _run_validate(tmp, scenarios, capabilities_matrix)


class TestWorkflowImportVerdict:
    """The File menu decides "is this a workflow file" from raw text BEFORE the canvas is
    touched, so a foreign or half-written file can never cost the user the workflow already
    on screen. parseWorkflowFileText is that pure verdict — testable without a FileReader."""

    def test_a_file_with_a_node_list_is_accepted(self, results):
        assert results['parseWorkflow']['valid'] is True
        assert results['parseWorkflow']['validKeys'] == 'connections,nodes'

    def test_non_json_is_named_as_a_parse_failure(self, results):
        assert results['parseWorkflow']['notjson'] == {'ok': False, 'reason': 'parse'}

    def test_json_without_a_node_list_is_named_as_not_a_workflow(self, results):
        assert results['parseWorkflow']['noNodes'] == {'ok': False, 'reason': 'nodes'}

    def test_an_empty_file_is_a_parse_failure_not_a_crash(self, results):
        assert results['parseWorkflow']['blank'] == {'ok': False, 'reason': 'parse'}


class TestSettingsPanel:
    """The panel HTML a user sees when they click a node — produced by the
    REAL openSettings(). The per-platform placeholder rule (the user's exact
    complaint: '平台选知乎就只能知乎') is pinned here end to end."""

    def test_zhihu_comments_panel_offers_only_zhihu_links(self, results):
        html = results['settings']['panel_zhihu_comments']
        assert 'https://www.zhihu.com/question/' in html
        assert 'weibo.com' not in html
        assert 'xiaohongshu.com' not in html
        assert 'settings.commentUrlsHintPlat' in html  # the selected-platform hint

    def test_naming_a_fed_column_disables_the_pasted_box(self, results):
        """The visible promise of the feed rule: once the column is named, the list
        box says in its own face that it will not be crawled."""
        fed = results['settings']['panel_zhihu_fed']
        assert re.search(r'<textarea[^>]*disabled', fed), fed
        # the same panel without a column keeps the box editable — the disable is
        # keyed off the fed column, not off comments mode in general. Assert on the
        # textarea rather than the whole panel: other controls (an unreachable engine
        # option) are legitimately disabled and must not hide this rule.
        plain = results['settings']['panel_zhihu_comments']
        assert not re.search(r'<textarea[^>]*disabled', plain), plain

    def test_weibo_comments_panel_offers_only_weibo_links(self, results):
        html = results['settings']['panel_weibo_comments']
        assert 'https://weibo.com/' in html
        assert 'zhihu.com' not in html
        assert 'xiaohongshu.com' not in html
        # the comments form has no CRAWL window (weibo's start_time/end_time stay hidden);
        # its own time filter is the separate comment_start / comment_end pair below
        assert 'start_time' not in html

    def test_data_source_comments_panel_offers_the_time_filter(self, results):
        """The backend's 评论时间 range had no input on a DATA-SOURCE comment node — only the
        legacy comment node hardcoded the two boxes. The boxes are the only route to
        ``comment_start`` / ``comment_end``, so the matrix-driven comments panel must render
        both ends and the hint that says "fill both or neither"."""
        html = results['settings']['panel_weibo_comments']
        assert "updateParam('n1','comment_start',this.value)" in html
        assert "updateParam('n1','comment_end',this.value)" in html
        assert 'settings.commentTimeHint' in html

    def test_xiaohongshu_comments_panel_offers_only_xhs_links(self, results):
        html = results['settings']['panel_xhs_comments']
        assert 'xiaohongshu.com/explore/' in html
        assert 'zhihu.com' not in html
        assert 'weibo.com' not in html

    def test_the_comment_form_renders_the_nested_reply_switch_as_a_checkbox(self, results):
        """A platform whose walk opens 楼中楼 must offer the switch, drawn by the shared renderer
        (the same ``settings-group`` checkbox every other boolean field uses)."""
        html = results['settings']['panel_xhs_comments']
        assert 'type="checkbox"' in html
        assert "updateParam('n1','include_replies',this.checked)" in html, html
        assert 'settings.includeReplies' in html

    def test_a_platform_without_replies_shows_no_switch(self, results):
        # wechat has no comment crawl at all, so the capability carries no such field.
        html = results['settings']['panel_wechat_stale']
        assert 'include_replies' not in html

    def test_wechat_ignores_a_stale_comments_flag_and_keeps_article_links(self, results):
        html = results['settings']['panel_wechat_stale']
        # no collect selector at all for WeChat, no comments textarea
        assert 'settings.collect' not in html
        assert 'settings.commentUrls' not in html
        # and the WeChat article-URL block IS there
        assert 'mp.weixin.qq.com/s/' in html

    def test_posts_mode_panel_offers_keyword_and_the_mode_selector(self, results):
        html = results['settings']['panel_zhihu_posts']
        assert 'settings.keyword' in html
        assert 'settings.collect' in html
        assert 'settings.commentUrls' not in html

    def test_legacy_comment_node_states_the_mix_is_deliberate(self, results):
        # The old standalone Comment node still crawls mixed links (each routed
        # by domain), so its panel must NOT pretend one platform is selected.
        html = results['settings']['panel_legacy_comment']
        assert 'settings.commentUrlsHintMixed' in html
        assert 'zhihu.com' in html and 'weibo.com' in html and 'xiaohongshu.com' in html

    def test_a_schema_form_is_drawn_from_the_manifest(self, results):
        """``name`` has no hand-written panel: its two fields, their labels, the placeholder and
        the layout hint are the manifest's declarations, rendered by the generic form."""
        html = results['settings']['panel_name']
        assert 'name.hint' in html
        assert 'settings.workflowName' in html and 'placeholder="name.unnamed"' in html
        assert "updateParam('n1','workflow_name',this.value)" in html
        assert 'settings.layoutOrder' in html and 'settings.layoutOrderHint' in html
        assert '<input class="settings-input" type="number" value="2"' in html

    def test_a_fieldless_type_states_its_one_precondition(self, results):
        html = results['settings']['panel_compile']
        assert 'settings.compileHint' in html
        assert 'updateParam(' not in html, 'compile has no parameters, so it must render no control'

    def test_a_type_the_catalogue_does_not_serve_is_named(self, results):
        """An empty form would read as "this node has no options"; the panel says the type is unknown."""
        html = results['settings']['panel_unknown_type']
        assert 'settings.unknownType' in html
        assert 'settings-renderer-refusal' in html

    def test_drop_null_panel_offers_the_delete_condition(self, results):
        """``how`` decides whether one empty cell drops a row or all of them do.
        With no field for it the user's choice did not exist and every run used
        the default — so the select itself is the thing under test."""
        html = results['settings']['panel_drop_null']
        assert "updateParam('n1','how'" in html
        assert 'settings.dropHow' in html and 'settings.dropHowAny' in html and 'settings.dropHowAll' in html

    def test_fill_null_panel_offers_method_as_well_as_value(self, results):
        html = results['settings']['panel_fill_null']
        assert "updateParam('n1','value'" in html
        assert "updateParam('n1','method'" in html
        assert 'settings.fillMethod' in html and 'settings.fillMethodValue' in html

    def test_bin_column_panel_offers_edges_and_labels(self, results):
        html = results['settings']['panel_bin_column']
        assert "updateParam('n1','bins'" in html, 'a bin count/edge list cannot be set without this field'
        assert "updateParam('n1','bin_labels'" in html
        assert 'settings.binEdges' in html and 'settings.binLabels' in html

    def test_xiaohongshu_splits_post_titles_from_post_body(self, results):
        """帖子标题 is a card-only keyword search; 帖子正文 takes a link list in the
        comments shape but reads body data, not comments — no comment knobs on it.
        """
        titles = results['settings']['panel_xhs_posts_titles']
        body = results['settings']['panel_xhs_posts_body']
        assert "updateParam('n1','keyword'" in titles
        assert "updateParam('n1','comment_preview'" not in titles
        assert "updateParam('n1','urls'" in body
        assert "updateParam('n1','comment_limit'" not in body
        assert "updateParam('n1','include_replies'" not in body
        assert "updateParam('n1','comment_preview'" not in body

    def test_other_platforms_do_not_offer_it(self, results):
        for panel in ('panel_zhihu_posts', 'panel_weibo_posts'):
            assert 'comment_preview' not in results['settings'][panel], f'{panel} has no comment preview to set'

    def test_the_comment_panel_offers_a_time_range_filter(self, results):
        """The standalone comment node can drop comments outside a calendar range; the two
        inputs are the only route to ``comment_start`` / ``comment_end``, which the backend
        filter reads. They belong to the comment node itself (no upstream condition, unlike the
        output node's crawl-window tag), so they render whenever the comment panel is open."""
        html = results['settings']['panel_legacy_comment']
        assert "updateParam('n1','comment_start',this.value)" in html
        assert "updateParam('n1','comment_end',this.value)" in html
        assert 'settings.commentStart' in html and 'settings.commentTimeHint' in html

    def test_the_output_panel_offers_the_run_time_in_the_filename(self, results):
        """The checkbox is the only route to ``params['filename_timestamp']``, which
        the backend reads when it names the file — and an unchecked box must render
        unchecked, or turning the option off would not survive a save/reload."""
        html = results['settings']['panel_output_csv']
        assert "updateParam('n1','filename_timestamp',this.checked)" in html
        assert 'settings.filenameTimestamp' in html
        assert '<input type="checkbox" checked ' not in html

    def test_a_panel_that_stored_the_option_shows_it_ticked(self, results):
        assert '<input type="checkbox" checked ' in results['settings']['panel_output_stamped']

    def test_the_time_range_checkbox_appears_only_when_an_upstream_set_a_window(self, results):
        """“文件名带时间范围” reaches ``filename_time_range``, and the backend now IGNORES
        it (still writing the file) when there is no single honest window. The panel goes one
        step further: it does not OFFER the box at all unless an upstream collection node set
        both a start and an end — a checkbox with nothing honest to append is a choice the
        user cannot act on. The timestamp box is unaffected; it asks nothing of the crawl."""
        plain = results['settings']['panel_output_csv']  # an output node with no upstream
        assert 'filename_timestamp' in plain, 'timestamp is always offered'
        assert 'filename_time_range' not in plain, 'no window upstream, so the range box is hidden'
        windowed = results['settings']['panel_output_windowed']  # a source set start+end upstream
        assert "updateParam('n1','filename_time_range',this.checked)" in windowed
        assert 'settings.filenameTimeRange' in windowed
        assert '<input type="checkbox" checked ' not in windowed, 'the default is off: old names must not move'

    def test_a_stored_time_range_renders_ticked(self, results):
        assert '<input type="checkbox" checked ' in results['settings']['panel_output_windowed_ranged'], (
            'a saved workflow that asked for the range, with a window upstream, must show it ticked'
        )

    def test_the_sentiment_panel_offers_all_four_methods_and_defaults_to_bert(self, results):
        """SnowNLP / sklearn / LLM / BERT all answer 正面·负面·中性. The untouched node now
        defaults to bert — the recommended main model — and the executor degrades it to SnowNLP
        with a printed line when bert cannot run, so an untouched node still answers on a machine
        without the stack. A workflow saved before the selector has no ``mode``; the panel's
        default and the executor's agree — never option #0 of whatever list is rendered."""
        default = results['settings']['panel_sentiment_default']
        for value in ('snownlp', 'ml', 'llm', 'bert'):
            assert f'<option value="{value}"' in default, f'{value} is not offered'
        assert '<option value="bert" selected>' in default, 'an untouched node must default to bert'
        assert '<option value="llm" selected>' not in default
        assert '<option value="snownlp" selected>' not in default
        assert 'mode.snownlp' in default and 'mode.bert' in default

    def test_the_polarity_band_is_offered_only_where_a_probability_is_produced(self, results):
        """SnowNLP answers a 0–1 probability, so the two cut-offs are its only honest
        knobs. ``ml`` and ``llm`` answer with a label they were trained or prompted to
        choose, and re-deciding that from their confidence figure would be the panel
        holding a second opinion about the model's own answer."""
        snownlp = results['settings']['panel_sentiment_snownlp']
        assert "updateParam('n1','pos_threshold'" in snownlp and "updateParam('n1','neg_threshold'" in snownlp
        assert 'settings.sentimentThresholdHint' in snownlp
        for panel in ('panel_sentiment_llm', 'panel_sentiment_bert'):
            assert 'pos_threshold' not in results['settings'][panel], f'{panel} offers a band it cannot read'

    def test_the_bert_panel_asks_for_the_model_it_cannot_guess(self, results):
        """No default model name is invented here: the node has to be told, because the
        operation refuses to run with a model nobody chose."""
        bert = results['settings']['panel_sentiment_bert']
        assert "updateParam('n1','bert_model'" in bert
        assert 'settings.bertModel' in bert and 'settings.bertModelHint' in bert
        assert 'trainMLModel' not in bert, 'the train button belongs to the sklearn path'

    def test_the_sentiment_panel_offers_training_only_for_the_local_classifier(self, results):
        """The 训练模型 button writes ``data/models/sentiment.pkl``, which only
        ``mode='ml'`` reads — offering it on another row would have the user train a model
        the run then ignores."""
        llm = results['settings']['panel_sentiment_llm']
        assert 'trainMLModel' not in llm
        assert 'pos_threshold' not in llm

    def test_the_crawl_panel_offers_the_record_stamp_from_the_matrix(self, results):
        """``part_timestamp`` is declared once, in the matrix's shared file block, so EVERY
        platform's crawl panel carries it — the panel renders the list rather than keeping
        its own copy of which knobs a crawl has."""
        for panel in ('panel_weibo_posts', 'panel_zhihu_posts', 'panel_xhs_posts_titles'):
            html = results['settings'][panel]
            assert "updateParam('n1','part_timestamp',this.checked)" in html, f'{panel} lost the shared file block'
            assert 'settings.partTimestamp' in html and 'settings.partTimestampHint' in html

    def test_ner_panel_offers_a_model_switch_and_the_category_filter(self, results):
        """Both fields are the only route to what the backend reads, and the
        default must stay on the rules: a workflow saved before the selector
        exists has no ``mode`` and must not start paying for a model."""
        default = results['settings']['panel_ner_default']
        assert "updateParam('n1','mode'" in default
        assert "updateParam('n1','entity_types'" in default
        assert 'settings.entityTypes' in default and 'settings.entityTypesHint' in default
        assert 'mode.regex' in default
        # An absent mode renders the rules option selected, not the model.
        assert '<option value="regex" selected>' in default
        assert '<option value="llm" selected>' not in default

    def test_ner_panel_shows_the_stored_choices(self, results):
        html = results['settings']['panel_ner_llm']
        assert '<option value="llm" selected>' in html
        assert 'value="PERSON,DATE"' in html

    def test_a_process_node_with_no_param_field_for_an_op_stays_honest(self, results):
        # keyword/cluster/emotion already had their fields; NER is the check that
        # an op with no parameters at all renders no leftovers.
        assert 'entity_types' not in results['settings']['panel_keyword']
        assert 'entity_types' not in results['settings']['panel_emotion_ml']

    def test_the_emotion_panel_offers_bert_and_defaults_to_it(self, results):
        """The six-class emotion path's transformer mode is now the DEFAULT; an untouched node
        runs the op's registered default model and the executor degrades it to ml (printed) when
        bert cannot run, so it still answers without a GPU."""
        default = results['settings']['panel_emotion_default']
        for value in ('llm', 'ml', 'bert'):
            assert f'<option value="{value}"' in default, f'{value} is not offered'
        assert '<option value="bert" selected>' in default, 'an untouched emotion node must default to bert'
        assert '<option value="llm" selected>' not in default
        assert 'mode.bert' in default

    def test_the_emotion_bert_panel_asks_for_the_model_it_cannot_guess(self, results):
        """Same refusal contract as sentiment: the bert row needs a model path the user chose,
        and the sklearn train button does not belong on it."""
        bert = results['settings']['panel_emotion_bert']
        assert "updateParam('n1','bert_model'" in bert
        assert "updateParam('n1','batch_size'" in bert
        assert 'settings.bertModel' in bert and 'settings.bertModelHint' in bert
        assert 'trainMLModel' not in bert, 'the train button belongs to the sklearn path'

    def test_the_emotion_ml_panel_keeps_only_the_train_button(self, results):
        ml = results['settings']['panel_emotion_ml']
        assert 'trainMLModel' in ml
        assert 'bert_model' not in ml

    def test_the_tendency_panel_defaults_to_bert_too(self, results):
        """The stance node shares emotion's transformer path (its corpus was distilled from the
        llm path) and now defaults to it; an untouched node runs the registered default and
        degrades to ml (printed) when bert cannot run."""
        default = results['settings']['panel_tendency_default']
        for value in ('llm', 'ml', 'bert'):
            assert f'<option value="{value}"' in default, f'{value} is not offered'
        assert '<option value="bert" selected>' in default
        assert '<option value="llm" selected>' not in default
        assert 'mode.bert' in default

    def test_the_tendency_bert_panel_asks_for_the_model_it_cannot_guess(self, results):
        bert = results['settings']['panel_tendency_bert']
        assert "updateParam('n1','bert_model'" in bert
        assert "updateParam('n1','batch_size'" in bert
        assert 'settings.bertModel' in bert and 'settings.bertModelHint' in bert
        assert 'trainMLModel' not in bert


class TestUrlRoutingContract:
    """urlPlatform is a JS copy of the Python router — pin them equal."""

    def test_js_and_python_agree_on_every_link_shape(self, results):
        for url, js_platform in results['url']:
            assert js_platform == platform_for(url), f'routing disagreement on {url}'

    def test_placeholder_shows_only_the_selected_platform(self, results):
        marker = {
            'zhihu': 'zhihu.com',
            'weibo': 'weibo.com',
            'xiaohongshu': 'xiaohongshu.com',
            'bilibili': 'bilibili.com',
            'douyin': 'douyin.com',
        }
        for platform, domain in marker.items():
            ph = results['placeholder'][platform]
            assert domain in ph, f'{platform} placeholder must show its own domain'
            for other, other_domain in marker.items():
                if other != platform:
                    assert other_domain not in ph, f'{platform} placeholder must not leak {other}'


class TestPlatformSwitch:
    def test_moving_to_wechat_resets_the_comments_mode(self, results):
        # WeChat has no comment adapter; leaving collect='comments' behind
        # would route article links into the comment engine and drop them all.
        assert results['platformSwitch']['zhihu_to_wechat'] == 'posts'

    def test_moving_between_crawl_platforms_keeps_the_mode(self, results):
        assert results['platformSwitch']['zhihu_to_weibo'] == 'comments'
        assert results['platformSwitch']['wechat_to_zhihu'] == 'comments'


APP_HARNESS = Path(__file__).resolve().parents[2] / 'frontend' / 'harness_app.mjs'

# (scenario id, panels opened BEFORE the click, click ancestry, expectation:
#  which of dashboard/history must STILL be open after the click)
_POPUP_CASES = [
    ('canvas-click-closes-all', ['dashboard-panel', 'history-panel'], ['#workspace'], set()),
    (
        'inside-history-keeps-both',
        ['dashboard-panel', 'history-panel'],
        ['#history-panel'],
        {'dashboard-panel', 'history-panel'},
    ),
    (
        'inside-dashboard-keeps-both',
        ['dashboard-panel', 'history-panel'],
        ['#dashboard-panel'],
        {'dashboard-panel', 'history-panel'},
    ),
    (
        'custom-select-menu-keeps-both',
        ['dashboard-panel', 'history-panel'],
        ['.cselect-menu'],
        {'dashboard-panel', 'history-panel'},
    ),
    ('suggestion-menu-keeps-history', ['history-panel'], ['.cand-menu'], {'history-panel'}),
    ('modal-dialog-keeps-history', ['history-panel'], ['#dialog-overlay'], {'history-panel'}),
    ('cookie-dialog-keeps-dashboard', ['dashboard-panel'], ['#cookie-dialog'], {'dashboard-panel'}),
    (
        # The 全屏图 window is a floating overlay the user opens FROM a dashboard cell;
        # clicking it (or its X to close) is NOT a click on the canvas, so it must not
        # dismiss the board behind it — that was the bug: the popup was treated as "outside".
        'fullscreen-chart-keeps-dashboard',
        ['dashboard-panel', 'history-panel'],
        ['#chart-fullscreen-panel'],
        {'dashboard-panel', 'history-panel'},
    ),
    (
        # The full-screen chart is stacked above the board: one click outside it must
        # close the chart only; the board waits for the next click.
        'fullscreen-outside-click-keeps-board',
        ['dashboard-panel', 'chart-fullscreen-panel'],
        ['#workspace'],
        {'dashboard-panel'},
    ),
    (
        'data-preview-keeps-dashboard',
        ['dashboard-panel', 'history-panel'],
        ['#data-preview-panel'],
        {'dashboard-panel', 'history-panel'},
    ),
    (
        'studio-overlay-keeps-dashboard',
        ['dashboard-panel', 'history-panel'],
        ['#studio-overlay'],
        {'dashboard-panel', 'history-panel'},
    ),
    ('settings-panel-is-outside', ['dashboard-panel'], ['#node-settings'], set()),
    ('nothing-open-is-harmless', [], ['#workspace'], set()),
]

_POPUP_SCENARIOS = [
    {'id': 'i18n-runtime'},
    *({'id': cid, 'open': opened, 'ancestors': anc} for cid, opened, anc, _ in _POPUP_CASES),
]


@pytest.fixture(scope='module')
def popup_results(tmp_path_factory):
    tmp = tmp_path_factory.mktemp('js-popup')
    sc_path = tmp / 'scenarios.json'
    sc_path.write_text(json.dumps(_POPUP_SCENARIOS, ensure_ascii=False), encoding='utf-8')
    proc = run_node(str(APP_HARNESS), str(JS_DIR), str(sc_path))
    assert proc.returncode == 0, f'popup harness failed: {proc.stderr}'
    return json.loads(proc.stdout)


class TestPopupOutsideClick:
    """The dashboard and history popups are floating windows: a click back
    into the workspace must dismiss them, but working INSIDE either popup —
    including its option menus, which render outside the panel DOM — may
    never discard anything (the user asked for exactly this pair)."""

    @pytest.mark.parametrize('case, _opened, _ancestors, expect', _POPUP_CASES, ids=[c[0] for c in _POPUP_CASES])
    def test_click_outcome(self, popup_results, case, _opened, _ancestors, expect):
        report = popup_results[case]
        for panel in ('dashboard-panel', 'history-panel'):
            assert report[panel] == (panel in expect), f'{panel} wrong for {case}'

    def test_the_fullscreen_chart_closes_before_the_board(self, popup_results):
        """One outside click closes only the stacked chart; the board must still be
        there for the next click. Closing both at once was the complaint."""
        report = popup_results['fullscreen-outside-click-keeps-board']
        assert report['chart-fullscreen-panel'] is False, 'the full-screen chart survived an outside click'
        assert report['dashboard-panel'] is True, 'one click closed the board under the chart'


class TestI18nRuntime:
    """The catalog itself, loaded from app.js and exercised — not regexed."""

    def test_the_two_languages_define_the_same_keys(self, popup_results):
        r = popup_results['i18n-runtime']
        assert r['onlyEn'] == [], 'keys defined only in EN'
        assert r['onlyZh'] == [], 'keys defined only in ZH'
        assert r['enCount'] > 100 and r['zhCount'] == r['enCount']

    def test_each_language_renders_its_own_words(self, popup_results):
        r = popup_results['i18n-runtime']
        assert r['enUpload'] != r['zhUpload']
        assert 'Upload' in r['enUpload']

    def test_an_unknown_language_falls_back_instead_of_crashing(self, popup_results):
        # 'de' ships no dictionary: the reader must still get English, and a
        # truly unknown key must echo itself (never a half-substituted mess).
        r = popup_results['i18n-runtime']
        assert r['fallback'] == r['enUpload']
        assert r['echo'] == 'totally.missing.key'


RUNSMGR_HARNESS = Path(__file__).resolve().parents[2] / 'frontend' / 'harness_runsmgr.mjs'


@pytest.fixture(scope='module')
def runsmgr(tmp_path_factory):
    runs = {
        'runs': [
            {
                'run_id': 'abc123',
                'workflow_name': '获取微博<script>',
                'status': 'interrupted',
                'resumable': True,
                'node_done': 2,
                'node_total': 3,
                'rows_kept': 17,
                'started_at': '2026-09-01 10:00',
                'duration_seconds': 90,
                'mode': 'serial',
                'wf_count': 1,
                'headless': 0,
            },
            {
                'run_id': 'def456',
                'workflow_name': '',
                'status': 'completed',
                'resumable': False,
                'node_done': 3,
                'node_total': 3,
                'rows_kept': 5,
                'started_at': '',
                'duration_seconds': None,
                'mode': 'serial',
                'wf_count': 1,
                'headless': 1,
            },
            {
                'run_id': 'par789',
                'workflow_name': '热门榜 + 周排行榜',
                'status': 'completed',
                'resumable': False,
                'node_done': 6,
                'node_total': 6,
                'rows_kept': 40,
                'started_at': '2026-09-22 09:00',
                'mode': 'parallel',
                'wf_count': 2,
                'headless': 1,
            },
            {
                'run_id': 'ser790',
                'workflow_name': '热门榜 + 周排行榜',
                'status': 'completed',
                'resumable': False,
                'node_done': 6,
                'node_total': 6,
                'rows_kept': 40,
                'started_at': '2026-09-22 09:30',
                'mode': 'serial',
                'wf_count': 2,
                'headless': 1,
            },
        ],
        'queue': [
            {'id': 'q1', 'workflow_name': '夜间增量', 'nodes': 4, 'queued_at': '2026-09-22T18:00:00'},
            {'id': 'q2', 'workflow_name': '', 'nodes': 2, 'queued_at': '2026-09-22T18:01:00'},
        ],
    }
    tmp = tmp_path_factory.mktemp('js-runsmgr')
    sc = tmp / 'runs.json'
    sc.write_text(json.dumps(runs, ensure_ascii=False), encoding='utf-8')
    proc = run_node(str(RUNSMGR_HARNESS), str(JS_DIR / 'workflow.js'), str(sc))
    assert proc.returncode == 0, f'runsmgr harness failed: {proc.stderr}'
    return json.loads(proc.stdout)


class TestRunDetailGrouping:
    """One record can hold several workflows, and its expansion has to say which is which.

    The user's complaint about a serial run was that 热门榜 and 周排行榜 were crowded into
    one row: the node list below the name was one pile, so nothing said which rows belonged
    to which workflow. The record keeps its single identity (every stored row, cursor and
    继续 offer is keyed on it) and the *expansion* does the separating — which makes the
    grouping itself a place a lie can appear on screen, and it is asserted on the real
    ``runsManager.detail`` rather than on a description of it.
    """

    def test_each_workflow_gets_its_own_heading_and_tally(self, runsmgr):
        grouped = runsmgr['grouped']
        assert grouped['html'], 'detail() rendered nothing at all'
        assert len(grouped['headers']) == 2, 'both workflows must be told apart'
        assert grouped['tally'] == [
            {'index': 0, 'name': '热门榜', 'ids': ['name-1', 'up-1']},
            {'index': 1, 'name': '周排行榜', 'ids': ['name-2', 'out-2', 'p-2']},
        ], grouped['tally']

    def test_the_expansion_names_the_workflows_the_run_skipped(self, runsmgr):
        """A disabled workflow leaves no node rows, so the expansion alone would
        read as "the canvas lost a workflow". The stored skipped list answers that
        inside the record itself."""
        assert 'SKIPPED(凌晨试跑)' in runsmgr['grouped']['html'], runsmgr['grouped']['html']
        # A record written before the field existed carries nothing: inventing a
        # skip line for it would claim a disable that never happened.
        assert 'SKIPPED(' not in runsmgr['grouped']['legacyHtml']

    def test_the_tally_counts_a_replayed_node_as_finished(self, runsmgr):
        # 周排行榜 holds done + restored + partial: two of three. ``restored`` belongs
        # with ``done`` (AGENTS: reuse has four rules, and this is one of them) — a tally
        # that forgot it would under-report the half the user already paid for, and one
        # that counted ``partial`` would over-report a node that starved.
        assert runsmgr['grouped']['tallyText'] == ['2/2 nodes', '2/3 nodes']
        assert runsmgr['grouped']['doneOf'] == {
            'done': True,
            'restored': True,
            'partial': False,
            'failed': False,
            'skipped': False,
            'running': False,
            'empty': False,
        }

    def test_a_one_workflow_record_grows_no_heading(self, runsmgr):
        """The heading exists to separate. Over the only workflow there is, it is noise."""
        assert runsmgr['grouped']['flatHeaders'] == []
        assert 'rm-node' in (runsmgr['grouped']['flatHtml'] or ''), 'the nodes must still be listed'

    def test_a_record_written_before_the_columns_existed_is_untouched(self, runsmgr):
        assert runsmgr['grouped']['legacyHeaders'] == []
        assert 'rm-node' in (runsmgr['grouped']['legacyHtml'] or '')

    def test_each_node_card_shows_its_own_wall_time(self, runsmgr):
        """The detail card now carries a per-node duration (run_store.get_run attaches
        duration_seconds). A node that ran renders its clock; a node with no value (a run
        still in flight, or a record written before the field existed) renders a dash, never
        a fabricated 00:00."""
        html = runsmgr['grouped']['flatHtml'] or ''
        assert 'rm-node-duration' in html
        assert '01:15' in html, 'up-1 (duration_seconds=75) shows MM:SS'
        assert '—' in html, 'out-1 (no duration) shows the dash, not a made-up 0'
        # A legacy record whose nodes have no duration_seconds still draws, all dashes.
        assert '—' in (runsmgr['grouped']['legacyHtml'] or '')


class TestPanelEscaping:
    """A node parameter is data, and the settings panel prints it into an attribute.

    Every panel is assembled by string concatenation, so one `"` inside a value closes
    `value="…"` and the rest of the string becomes MARKUP: an edited workflow file — or
    a column name that came out of somebody's crawl — ran as a script the moment the
    node was opened. It is asserted over every panel this file can render rather than
    over one example, because the hole was per-field and a field written tomorrow
    forgets the same way.
    """

    def test_no_panel_prints_its_parameter_as_markup(self, results):
        offenders = {
            key: html for key, html in results['settings'].items() if key.startswith('hostile_') and HOSTILE in html
        }
        assert offenders == {}, 'the raw payload reached the panel HTML: ' + ', '.join(offenders)

    def test_the_poisoned_value_still_arrives_just_not_as_a_tag(self, results):
        """A panel that simply dropped the field would pass the test above by
        silencing the user's own value, so the escaped form must be present."""
        missing = []
        for pid, _ntype, params in _PANELS:
            poisoned = [key for key, value in params.items() if _poison(params)[key] == HOSTILE and value]
            if not poisoned:
                continue
            if '&quot;&gt;&lt;img' not in results['settings']['hostile_' + pid]:
                missing.append(f'{pid}({",".join(poisoned)})')
        assert missing == [], 'the panel lost the parameter instead of escaping it: ' + ', '.join(missing)

    def test_the_poison_batch_actually_poisons_the_panels_it_claims(self):
        """The two assertions above are vacuous if nothing was poisoned — and a
        panel whose every field is a selector is exactly that."""
        poisoned_panels = [pid for pid, _t, params in _PANELS if any(v == HOSTILE for v in _poison(params).values())]
        assert len(poisoned_panels) >= 12, f'only {poisoned_panels} carry a hostile value'

    def test_a_node_type_and_a_select_label_are_escaped_too(self):
        """A node ``type`` is read straight from an edited workflow file, and ``nodeTypeWord``
        returns it verbatim when the catalogue has no key. A select label is equally data: the
        account selector prints a user-typed name, and an off-list stored value becomes its own
        option's label. Both used to be concatenated raw."""
        source = (JS_DIR / 'panels' / 'settings.js').read_text(encoding='utf-8')
        assert 'escapeHtml(nodeTypeWord(node.type))' in source
        assert 'escapeHtml(String(item.label))' in source

    def test_the_panel_this_harness_cannot_render_escapes_where_it_is_written(self):
        """``renderResumeSettings`` fills itself from an awaited fetch, so the HTML
        this file captures is the “没有可续跑记录” placeholder — the run/node selects
        and the row limit never appear. They take server data (a run id, a node id)
        into attributes, so they are pinned at the line that writes them instead.
        """
        source = (JS_DIR / 'panels' / 'settings.js').read_text(encoding='utf-8')
        for site in (
            "'<option value=\"' + escapeHtml(r.run_id) + '\"'",
            "'<option value=\"' + escapeHtml(n.node_id) + '\"'",
            'escapeHtml(p.resume_limit || 0)',
        ):
            assert site in source, f'the resume panel no longer escapes: {site}'


def _rows(html):
    """Each record's own <tr>, split on the row OPENING tag.

    Not ``split('<tr>')``: a row carries attributes (``data-run-id`` is how the panel
    re-finds a record after its detail fetch lands), and a split that only recognises the
    bare tag returns one giant chunk — every assertion then reads the whole table, and a
    chip that belongs to another row looks like a lie told about this one.
    """
    return re.split(r'<tr\b', html)


class TestRunRecordsPanel:
    """The 运行记录 table is the resume funnel: wrong buttons here either
    discard paid-for data or pretend a dead run is alive."""

    def test_resumable_run_offers_continue_and_restart(self, runsmgr):
        html = runsmgr['html']
        assert "runsManager.continueRun('abc123')" in html
        assert "runsManager.restart('abc123')" in html

    def test_a_detail_row_lands_in_the_table_the_user_is_looking_at(self, runsmgr):
        """The row captured before the fetch is an orphan once the panel has redrawn.

        `detail()` used to take `btn.closest('tr')` before `await fetch(...)` and insert
        under it afterwards. The console keeps the run list current while a run lives —
        which is exactly when a person opens a detail — so the clicked row was regularly
        replaced mid-flight: the expansion went into a detached subtree (nothing appeared),
        and `_detail` was set anyway, which is the flag that stops auto-refresh. So the
        panel went quiet *and* blank: the worst of both, and only a restart of the page or
        a manual refresh repaired it.
        """
        race = runsmgr['race']
        assert race['landed'] == 1, f'the expansion did not land in the live table: {race}'
        assert race['flagMatchesWhatIsShown'] is True, race
        assert race['rowsShown'] >= 3, f'the redraw was not a real replacement: {race}'
        assert race['collapses'] is True, 'the same button no longer closes its own row'
        # A record that left the list mid-flight has nowhere to go — and must not claim
        # the reading flag that would freeze the panel for a detail nobody can see.
        assert race['vanishedDrawsNothing'] is True, race

    def test_a_finished_run_offers_neither(self, runsmgr):
        # Split rows so the assertions can't borrow each other's buttons.
        rows = _rows(runsmgr['html'])
        finished = next(r for r in rows if 'def456' in r)
        assert 'continueRun' not in finished
        assert 'restart' not in finished

    def test_progress_and_row_counts_read_honestly(self, runsmgr):
        rows = _rows(runsmgr['html'])
        interrupted = next(r for r in rows if 'abc123' in r)
        assert '2/3' in interrupted, 'node progress must be done/total'
        assert '>17<' in interrupted, 'kept rows must show'

    def test_status_labels_map_every_known_state(self, runsmgr):
        assert 'interrupted' in runsmgr['html']
        assert 'completed' in runsmgr['html']

    def test_the_table_shows_a_finished_run_duration_and_a_dash_when_none(self, runsmgr):
        html = runsmgr['html']
        assert 'duration' in html, 'the run table must have a duration column'
        assert '01:30' in html, 'a 90s run renders as MM:SS'
        assert '—' in html, 'a run with no duration (still open) shows a dash, not 0'

    def test_a_workflow_name_is_escaped_not_executed(self, runsmgr):
        # The name is user data straight from runs.db — markup must not live.
        assert '<script>' not in runsmgr['html']
        assert '&lt;script&gt;' in runsmgr['html']

    def test_an_unnamed_run_still_has_a_label_and_empty_count_hidden(self, runsmgr):
        assert runsmgr['count'] == '(4)'
        assert 'unnamed' in runsmgr['html'], 'a blank name must fall back to a label'

    def test_a_parallel_record_shows_every_workflow_it_ran(self, runsmgr):
        """One record for several workflows is correct; showing one name out of
        two is what made the user look for the 'missing' second record."""
        rows = _rows(runsmgr['html'])
        parallel = next(r for r in rows if 'par789' in r)
        assert '热门榜 + 周排行榜' in parallel
        assert 'PARALLEL(2)' in parallel, 'the chips are the only place ×N can be read'
        assert 'HEADLESS' in parallel
        single = next(r for r in rows if 'def456' in r)
        assert 'PARALLEL' not in single, 'a one-workflow run must not claim otherwise'
        assert 'HEADLESS' in single, 'the window mode is stored for every run, not just parallel ones'

    def test_the_chips_come_from_the_mode_not_from_the_count(self, runsmgr):
        """The count says how many workflows the canvas held; only the mode says
        whether they actually overlapped. Reading the count alone labelled a 串行 run
        ``并行 ×2`` — a concurrency that never happened, on the one screen a user reads
        a past run's shape from."""
        cases = runsmgr['tagCases']
        assert cases['parallelHeadless'] == ['PARALLEL(2)', 'HEADLESS']
        assert cases['parallelVisible'] == ['PARALLEL(3)', 'WINDOW']
        assert cases['serialHeadless'] == ['SERIAL(2)', 'HEADLESS']
        assert cases['singleParallel'] == ['HEADLESS'], 'a lone parallel workflow had no concurrency to report'
        # A serial record IS one workflow, so it names the mode even at ×1 (user directive).
        assert cases['singleSerial'] == ['SERIAL(1)', 'WINDOW'], cases['singleSerial']
        # forced_visible is a retired column (#148: nothing forces a window into a headless run),
        # so it must be inert — a legacy row carrying the flag still reads “无头”, never a mixed
        # chip. If tags() ever relabels a headless request on this flag again, this goes red.
        assert cases['headlessForcedWindow'] == ['SERIAL(1)', 'HEADLESS'], cases['headlessForcedWindow']
        assert cases['headlessClean'] == ['SERIAL(1)', 'HEADLESS'], cases['headlessClean']
        assert cases['windowIgnoringFlag'] == ['SERIAL(1)', 'WINDOW'], cases['windowIgnoringFlag']
        # Disabled workflows must be NAMED on the record, not silently absent: a run
        # read back later has to show what it deliberately skipped (and a clean run
        # grows no chip from an empty field).
        assert cases['skippedNames'] == ['SERIAL(1)', 'HEADLESS', 'SKIPPED(热身 + 夜间)'], cases['skippedNames']
        assert cases['skippedNone'] == ['SERIAL(1)', 'HEADLESS'], cases['skippedNone']

    def test_a_serial_record_with_two_workflows_says_serial(self, runsmgr):
        rows = _rows(runsmgr['html'])
        parallel = next(r for r in rows if 'par789' in r)
        serial = next(r for r in rows if 'ser790' in r)
        assert '热门榜 + 周排行榜' in parallel and 'PARALLEL(2)' in parallel
        assert '热门榜 + 周排行榜' in serial, 'both spellings of the name are still one record'
        assert 'SERIAL(2)' in serial
        assert 'PARALLEL' not in serial, f'the panel claims a concurrency this run did not have: {serial}'

    def test_every_recorded_run_can_be_turned_into_a_report(self, runsmgr):
        """A stored run is reportable whether or not it finished: the tables the
        node settled are there either way, and a partial run is exactly when a
        written account of what was collected has value."""
        assert runsmgr['reports'] == 4
        assert "runsManager.report('abc123')" in runsmgr['html']
        assert "runsManager.report('def456')" in runsmgr['html']

    def test_a_workflow_name_never_travels_inside_an_onclick(self, runsmgr):
        # The name is user text; the button carries only the run id and looks the
        # name up from the rows the panel is holding.
        assert runsmgr['nameInHandler'] is False

    def test_the_waiting_list_is_drawn_above_the_finished_records(self, runsmgr):
        """Queue and history share one panel on purpose: 'what has not started'
        and 'what has run' are the same question asked at different times."""
        html = runsmgr['html']
        assert 'WAITING(2)' in html
        assert runsmgr['queueRows'] == 2
        assert '夜间增量' in html
        # An unnamed queued workflow still gets a row, with the fallback label —
        # a blank cell reads as a rendering bug.
        assert html.index('WAITING(2)') < html.index('abc123'), 'the queue must come first'

    def test_cancelling_a_queued_run_posts_its_queue_id(self, runsmgr):
        post = runsmgr['posts'][0]
        assert post['url'] == '/api/workflow/queue/cancel'
        assert post['body'] == {'id': 'q1'}
        assert runsmgr['toasts'] == ['REMOVED']

    def test_a_continue_is_never_parked_behind_another_run(self, runsmgr):
        """The banner names a record that retention can age out while it waits,
        and a continue that starts late is a cold re-crawl with a friendly name."""
        body = runsmgr['resumeBody']
        assert body['resume_run_id'] == 'r-int'
        assert body['queue'] is False, 'a 继续 must fail fast, not join the queue'

    def test_an_ordinary_run_still_queues_when_the_server_is_busy(self, runsmgr):
        body = runsmgr['plainBody']
        assert body['resume_run_id'] == ''
        assert body['queue'] is True, 'the queue is for ordinary presses only'

    def test_every_request_that_needs_rows_names_its_workflow(self, runsmgr):
        """A recorded run is looked up by workflow name after a restart, and
        ``node-2`` exists on every canvas — an unnamed request would have to be
        answered by guessing."""
        assert runsmgr['resumeBody']['workflow_name'] == '夜间增量'
        assert runsmgr['plainBody']['workflow_name'] == '夜间增量'
        preview = runsmgr['previewBody']
        assert preview['node_id'] == 'node-1', 'the preview reads the node it sits downstream of'
        assert preview['workflow_name'] == '夜间增量'

    def test_the_name_node_label_decides_what_a_run_is_called(self, runsmgr):
        """Same precedence the backend applies when it records the run: label,
        then the saved file name. Anything else and the two sides file the same
        work under two different names.

        ``runName`` is also what the request body carries, so the composed
        spelling and the record shown in the panel cannot disagree.
        """
        assert runsmgr['runName'] == {
            'fromNode': '周报表',
            'fromTwo': '周报表 + 明细表',
            'fromFile': '夜间增量',
            'none': '',
        }
        assert runsmgr['twoNodeBody']['workflow_name'] == '周报表 + 明细表'
        assert runsmgr['twoNodeToasts'] == [], f'a refused run would show as a missing POST: {runsmgr["twoNodeToasts"]}'


class TestRunRecordsTabs:
    """当前工作流 vs 全部记录, and the one record whose results are on screen.

    These are different questions: the first decides what this canvas may load,
    the second manages every run this machine ever made. Loading is offered only
    in the first, because rows keyed by node id are guaranteed to line up there —
    an orphan record from another shape must not graft its table onto this one.
    The first also carries the workflow file name so a canvas that grew a second
    component still finds the records of the file it came from.
    """

    def test_the_current_workflow_tab_posts_the_canvas_and_marks_the_loaded_run(self, runsmgr):
        tab = runsmgr['runsTab']
        assert tab['posted'] == 1, 'the tab did not ask the server once'
        assert tab['waitedForRestore'] is True, 'the tab classified a half-restored canvas'
        assert tab['bodyHasWorkflow'] is True, 'the question needs the canvas structure'
        assert tab['bodyHasWorkflowName'] is True, 'the file name is needed to find records of a grown canvas'
        assert tab['tabLabels'] == [True, True], 'both tabs must be named'
        assert tab['activeIsWorkflow'] is True, tab
        assert tab['loadedNote'] is True, 'the loaded record was not announced above the table'
        assert tab['loadedTagRows'] == 1, 'exactly one row is the loaded one'
        assert tab['loadButtons'] == 2, 'every row in this tab must be loadable'
        assert tab['reloadButton'] is True and tab['loadButton'] is True, tab

    def test_the_all_records_tab_keeps_the_state_but_offers_no_cross_workflow_load(self, runsmgr):
        tab = runsmgr['runsTab']
        assert tab['allActive'] is True
        assert tab['allHasNoLoad'] is True, 'an unrelated run must not offer to load into this canvas'
        assert tab['allStillMarksLoaded'] is True, 'switching lists must not hide which run is loaded'

    def test_an_empty_current_workflow_points_at_the_list_that_has_the_records(self, runsmgr):
        tab = runsmgr['runsTab']
        assert tab['emptySaysNoMatch'] is True, 'the empty message must say no record matched'
        assert tab['emptyHasAllLink'] is True, 'an empty 当前工作流 must offer the 全部记录 tab'


class TestThePanelFollowsALiveRun:
    """The 运行记录 panel is now a live view, not a snapshot.

    The user's complaint had a precise shape: 停止 closed the browsers instantly,
    but the row went on saying 运行中 — because re-reading the panel had been
    left to happenstance. These scenarios drive the real runsManager through a
    fake server whose answers change between reads: the panel must follow a live
    run, must not yank an expansion the user is reading, must stay silent when
    closed, and — after a stop whose verdict lands late — must keep re-reading
    until no row still claims to be running, then show the settled state.
    """

    def test_a_closed_panel_asks_the_server_for_nothing(self, runsmgr):
        assert runsmgr['follow']['closedAsksForNothing'] is True

    def test_an_open_panel_follows_the_live_run(self, runsmgr):
        assert runsmgr['follow']['followedLive'] is True, 'the running row was not re-read'

    def test_an_expanded_detail_row_pauses_the_follow(self, runsmgr):
        assert runsmgr['follow']['pausedForReading'] is True, (
            'a live refresh re-rendered the table out from under a row being read'
        )

    def test_awaiting_the_settle_re_reads_until_the_verdict_lands(self, runsmgr):
        follow = runsmgr['follow']
        assert follow['spun'] == 3, f'it stopped re-reading too early or never stopped: {follow["spun"]}'
        assert follow['settled'] is True
        assert follow['showedVerdict'] is True, 'the panel never rendered the settled record'

    def test_a_row_the_stop_request_wrote_is_still_being_watched(self, runsmgr):
        """`stopping` is written by the Stop request itself and carries no verdict, so
        watching only for 运行中 would end the poll at the very moment the record left
        that status — leaving 正在停止 on screen until somebody reopened the panel.
        """
        follow = runsmgr['follow']
        assert follow['stoppingKeptWatching'] == 3, (
            f'it gave up on a row that had no verdict yet, or never stopped: {follow["stoppingKeptWatching"]}'
        )
        assert follow['stoppingSettled'] is True, follow
        assert follow['stoppingLabel'] == 'stopping', f'the panel has no word for its own state: {follow}'
        assert follow['stoppingChip'] is True, 'the row wore no chip of its own'
        assert follow['stoppingWord'] is True, 'the label fell back to some other status'
        assert 'continueRun' not in follow['stoppingHandlers'], follow['stoppingHandlers']
        assert 'restart' not in follow['stoppingHandlers'], follow['stoppingHandlers']

    def test_the_watch_outlasts_the_longest_tail_measured_on_a_real_machine(self, runsmgr):
        """停止 is honoured when the *worker* says so, and a worker can be inside one
        model request for 600 s (measured on this machine: a 300 s timeout, then the
        retry ladder again). The watch ran out at 240 × 500 ms = 120 s, so the row kept
        reading 正在停止 after the record had a verdict — the same lie by omission the
        bound was supposed to prevent.
        """
        follow = runsmgr['follow']
        assert follow['longTailSettled'] is True, follow
        assert follow['longTailReads'] > 240, (
            f'the default watch gave up after {follow["longTailReads"]} reads, well inside the tail a real run takes'
        )
        assert follow['watchMs'] >= 600000, follow['watchMs']

    def test_a_status_this_build_has_no_word_for_is_not_called_completed(self, runsmgr):
        """A history panel is read for what happened; an unrecognised stored value must
        show that value rather than borrow the friendly verdict."""
        assert runsmgr['follow']['unknownLabel'] == 'undone-by-a-stranger', runsmgr['follow']


class TestCompileAndPdfGate:
    """The output panel's format dropdown narrows to PDF only when it is fed a chart / compile —
    the exact rule the backend enforces, checked here against the REAL workflow.js."""

    def test_the_output_dropdown_offers_only_pdf_behind_a_chart(self, results):
        html = results['settings']['panel_output_pdf_gate']
        assert 'value="pdf"' in html, 'a chart-fed save must offer PDF'
        assert 'value="csv"' not in html, 'the tabular formats must disappear when the source is a chart'

    def test_the_output_dropdown_hides_pdf_behind_a_table(self, results):
        html = results['settings']['panel_output_no_gate']
        assert 'value="csv"' in html
        assert 'value="pdf"' not in html, 'a table-fed save must not be offered PDF'


class TestModelAgreementChart:
    """The 模型一致率 settings panel: three semantic fields and no x/y box (the chart reads the
    tidy 模型/标签/原行 table)."""

    def test_the_agreement_panel_offers_its_three_fields_and_no_x_field(self, results):
        html = results['settings']['panel_visualize_model_agreement']
        for label in ('settings.modelField', 'settings.agreementLabelField', 'settings.idField'):
            assert label in html, (label, html)
        assert 'settings.xField' not in html, 'a chart with no x/y must not render an x field box'


class TestChartFormIsTheDeclaration:
    """Which boxes the chart panel shows is the chart registry's answer, rendered by the real
    panel: a scatter gets two value axes and no aggregation, a heatmap two category axes plus the
    aggregate, a stacked-share chart its column list, and a type the build no longer serves is
    named instead of silently drawing the bar form."""

    def test_a_scatter_gets_two_value_fields_and_no_aggregation(self, results):
        html = results['settings']['panel_visualize_scatter']
        assert 'settings.xField' in html and 'settings.yField' in html
        assert 'settings.agg' not in html, 'a scatter never aggregates its axes'

    def test_a_heatmap_gets_its_two_category_axes_and_the_aggregate(self, results):
        html = results['settings']['panel_visualize_heatmap']
        assert 'settings.xFieldCat1' in html and 'settings.yFieldCat2' in html
        assert "'x_field'" in html and "'y_field'" in html
        assert 'settings.agg' in html

    def test_a_stacked_share_chart_gets_its_column_list(self, results):
        html = results['settings']['panel_visualize_stack']
        assert 'settings.stackFields' in html and 'hint.stackFields' in html
        assert "updateParam('n1','stack_fields',this.value)" in html

    def test_a_dual_axis_chart_gets_the_right_axis_field_and_hint(self, results):
        html = results['settings']['panel_visualize_dual']
        assert 'settings.y2Field' in html and 'hint.dualLine' in html
        assert 'settings.agg2' in html

    def test_a_type_the_catalogue_does_not_serve_is_named(self, results):
        html = results['settings']['panel_visualize_unknown']
        assert 'settings.unknownChart' in html
        assert 'settings-renderer-refusal' in html
        assert 'settings.xField' not in html, 'no field form may be painted for an unknown type'

    def test_a_bibliometric_view_states_where_its_columns_come_from(self, results):
        html = results['settings']['panel_visualize_biblio']
        assert 'biblio.ui.chartHint' in html
        assert 'settings.xField' not in html, 'a biblio view reads fixed columns, not user boxes'

    def test_a_named_problem_offers_its_mechanical_fix_and_the_button_applies_it(self, results):
        """``engine.chart_unknown`` carries ``{'set': {'chart_type': 'bar'}}``: the panel renders a
        button for it and pressing it writes the declared default through ``updateParam``."""
        html = results['settings']['panel_fix_unknown_chart']
        assert 'btn.applyFix' in html
        assert 'applyValidationFix' in html
        fix = results['fixes']['panel_fix_unknown_chart']
        assert fix['before']['chart_type'] == 'moonbase'
        assert fix['after']['chart_type'] == 'bar'


#: A parameter whose field writes it through a dedicated handler instead of the generic
#: ``updateParam('node','key',…)``. ``entity_type`` is the one: changing it also changes which
#: columns the node expects, so it has its own writer.
PANEL_WRITERS = {'entity_type': 'updateBiblioEntity'}


def _panel_has_a_field_for(html: str, key: str) -> bool:
    if f"'{key}'" in html:
        return True
    writer = PANEL_WRITERS.get(key)
    return bool(writer) and writer in html


class TestBiblioPanelReachability:
    """Every parameter the bibliometrics server knows has to be settable from the panel.

    The node has forty-odd parameters and the settings panel is the only way to reach any of
    them, so a parameter added to ``biblio_schema.DEFAULTS`` without a field is a setting no
    researcher can use — and a parameter the panel shows that the server does not read is a box
    that lies. This walks the server's own list rather than a copy of the panel."""

    def test_every_server_parameter_has_a_field(self, results):
        html = results['settings']['panel_biblio_keyword']
        missing = sorted(key for key in BIBLIO_DEFAULTS if not _panel_has_a_field_for(html, key))
        assert missing == [], f'parameters the panel cannot set: {missing}'

    def test_the_panel_writes_no_parameter_the_server_does_not_read(self, results):
        html = results['settings']['panel_biblio_keyword']
        written = set(re.findall(r"updateParam\('[^']+','([a-z_]+)'", html))
        unknown = sorted(written - set(BIBLIO_DEFAULTS))
        assert unknown == [], f'fields for parameters the server never reads: {unknown}'

    def test_the_pathfinder_controls_carry_the_values_stored_on_the_node(self, results):
        """A field that renders its own default instead of the stored value rewrites the user's
        canvas the first time they touch anything else in the panel."""
        html = results['settings']['panel_biblio_keyword']
        assert 'value="2" selected' in html, 'the r select did not come up on the stored exponent'
        assert 'value="3"' in html and 'value="0.8"' in html, 'the depth/fraction boxes are not the stored ones'
