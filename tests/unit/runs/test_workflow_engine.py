"""Tests for the DAG parser/scheduler in engine/workflow.py.

The engine is the piece that turns the canvas into an execution order, so the
contracts pinned here are the ones the executor silently relies on:

- a cycle is *always* fatal for both orderings, with one shared message, and
  that message is translated and names the nodes in the loop,
- an isolated node still gets scheduled (it is a workflow of its own; only a lone
  data source is refused, because engine.source_no_downstream asks for a sink),
- several disconnected sub-workflows are split, ordered by creation index,
- ``validate()`` returns ready-to-print translated text, never a key, and says
  nothing about node types the engine does not own (``resume`` and friends).
"""

import pytest

from engine.workflow import WorkflowEngine, effective_workflow, is_effectively_enabled, node_label
from i18n import get_lang, set_lang, t

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures('seeded_logins')]
#: Almost every case in this file builds a crawl node, and a node whose account has no
#: cookie is now refused before it runs (#28) — so "this machine has logins" is a
#: precondition of the file, not of one case. The cases that DO talk about the rule point
#: ``Config.COOKIE_DIR`` at their own tmp directory, which is why seeding them changes
#: nothing they assert.


@pytest.fixture
def en():
    """Pin English message rendering, then hand the thread's language back."""
    previous = get_lang()
    set_lang('en')
    try:
        yield
    finally:
        set_lang(previous)


def _validate_without_the_data_source_downstream_rule(self, samples=None, columns=None):
    """This file pins ONE rule per case on graphs that are not necessarily wired through; the
    data-source-must-connect-a-downstream rule has its own pinned cases in
    ``tests/unit/capabilities/test_source_manifest.py``. Filter it off the engine's own error list
    — nothing about any other node's legality is hidden."""
    return [
        entry['message']
        for entry in self.validate_detailed(samples=samples, columns=columns)
        if entry['severity'] == 'error' and entry['code'] != 'engine.source_no_downstream'
    ]


@pytest.fixture(autouse=True)
def _one_rule_per_case(monkeypatch):
    monkeypatch.setattr(WorkflowEngine, 'validate', _validate_without_the_data_source_downstream_rule)


def _node(nid, ntype='source', **extra):
    node = {'id': nid, 'type': ntype, 'params': {'keyword': '三亚'}}
    node.update(extra)
    return node


def _wf(nodes, connections, settings=None):
    workflow = {'nodes': nodes, 'connections': connections}
    if settings is not None:
        workflow['settings'] = settings
    return workflow


def _chain():
    nodes = [_node('node-1'), _node('node-2', 'analysis'), _node('node-3', 'output')]
    conns = [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'node-3'}]
    return _wf(nodes, conns)


# ─── construction ──────────────────────────────────────────────────────


class TestConstruction:
    def test_nodes_are_indexed_by_id(self):
        engine = WorkflowEngine(_chain())
        assert list(engine.nodes) == ['node-1', 'node-2', 'node-3']
        assert engine.nodes['node-2']['type'] == 'analysis'

    def test_missing_keys_default_to_empty_containers(self):
        engine = WorkflowEngine({})
        assert engine.nodes == {}
        assert engine.connections == []
        assert engine.settings == {}
        assert engine.topological_sort() == []
        assert engine.group_by_level() == []
        assert engine.find_workflows() == []
        # Parsing an absent definition is not an error, but RUNNING one is: a canvas
        # with no nodes has nothing to complain about field by field, and used to
        # "complete" at 0/0.
        assert engine.validate() == [t('engine.empty_canvas')]

    def test_executor_is_kept_for_subworkflows(self):
        sentinel = object()
        engine = WorkflowEngine(_chain(), executor=sentinel)
        assert engine.executor is sentinel


# ─── ordering ──────────────────────────────────────────────────────────


class TestOrdering:
    def test_topological_sort_respects_every_edge(self):
        order = WorkflowEngine(_chain()).topological_sort()
        assert [order.index(n) for n in ('node-1', 'node-2', 'node-3')] == [0, 1, 2]

    def test_topological_sort_includes_isolated_nodes(self):
        wf = _wf([_node('node-1'), _node('node-2')], [])
        assert sorted(WorkflowEngine(wf).topological_sort()) == ['node-1', 'node-2']

    def test_topological_sort_rejects_a_cycle(self, en):
        conns = [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'node-1'}]
        with pytest.raises(ValueError, match='cycle') as err:
            WorkflowEngine(_wf([_node('node-1'), _node('node-2')], conns)).topological_sort()
        # The message has to name the nodes in the loop: the canvas shows the
        # cycle on screen, and an English exclamation pointed at nothing.
        assert 'node-1' in str(err.value) and 'node-2' in str(err.value)

    def test_group_by_level_bundles_independent_nodes(self):
        nodes = [_node('node-1'), _node('node-2', 'analysis'), _node('node-3', 'analysis')]
        conns = [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-1', 'to': 'node-3'}]
        levels = WorkflowEngine(_wf(nodes, conns)).group_by_level()
        assert [set(level) for level in levels] == [{'node-1'}, {'node-2', 'node-3'}]

    def test_group_by_level_matches_topological_sort_partition(self):
        levels = WorkflowEngine(_chain()).group_by_level()
        assert [n for level in levels for n in level] == WorkflowEngine(_chain()).topological_sort()

    def test_group_by_level_rejects_a_cycle(self, en):
        conns = [
            {'from': 'node-1', 'to': 'node-2'},
            {'from': 'node-2', 'to': 'node-3'},
            {'from': 'node-3', 'to': 'node-1'},
        ]
        nodes = [_node('node-1'), _node('node-2', 'analysis'), _node('node-3', 'output')]
        with pytest.raises(ValueError, match='cycle') as err:
            WorkflowEngine(_wf(nodes, conns)).group_by_level()
        assert 'node-1' in str(err.value) and 'node-3' in str(err.value)


# ─── sub-workflows ─────────────────────────────────────────────────────


class TestSubworkflows:
    def _two_workflows(self):
        nodes = [
            _node('node-1'),
            _node('node-2', 'output', operation='save'),
            _node('node-7'),
            _node('node-8', 'analysis'),
        ]
        conns = [
            {'from': 'node-1', 'to': 'node-2'},
            {'from': 'node-7', 'to': 'node-8'},
            {'from': 'node-8', 'to': 'node-1'},
        ]
        return _wf(nodes, conns)

    def test_find_workflows_uses_undirected_connectivity(self):
        components = WorkflowEngine(_chain()).find_workflows()
        assert components == [{'node-1', 'node-2', 'node-3'}]

    def test_find_workflows_splits_disconnected_graphs(self):
        engine = WorkflowEngine(_wf([_node('node-1'), _node('node-5', 'process', operation='p')], []))
        assert engine.find_workflows() == [{'node-1'}, {'node-5'}]

    def test_find_workflows_follows_edges_backwards(self):
        # A -> B, C -> B: one component, even though B has no outbound edge.
        wf = _wf(
            [_node('node-1'), _node('node-2', 'output', operation='s'), _node('node-3')],
            [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-3', 'to': 'node-2'}],
        )
        assert WorkflowEngine(wf).find_workflows() == [{'node-1', 'node-2', 'node-3'}]

    def test_sort_workflows_orders_by_lowest_node_index(self):
        components = [{'node-7', 'node-8'}, {'node-1', 'node-2'}, {'node-3'}]
        ordered = WorkflowEngine.sort_workflows(components)
        assert [min(c) for c in ordered] == ['node-1', 'node-3', 'node-7']

    def test_sort_workflows_uses_the_minimum_not_the_first_id(self):
        ordered = WorkflowEngine.sort_workflows([{'node-9', 'node-2'}, {'node-3'}])
        assert ordered == [{'node-9', 'node-2'}, {'node-3'}]

    def test_sort_workflows_of_nothing_is_nothing(self):
        assert WorkflowEngine.sort_workflows([]) == []

    def test_a_workflow_with_otherly_named_nodes_still_orders(self):
        """A hand-edited workflow file is allowed to name its nodes anything.

        Reading the id suffix with ``int()`` used to raise ValueError on 'n1',
        and because nothing between ``sort_workflows`` and the HTTP handler
        caught it, the entire run died before any node executed — a file that
        could have been run in a strange order instead ran not at all.
        """
        ordered = WorkflowEngine.sort_workflows([{'n1', 'n2'}, {'node-1', 'node-2'}, {'beta'}])
        # Numbered ids first, in their creation order; the rest by name, which
        # is the only order left to them.
        assert ordered == [{'node-1', 'node-2'}, {'beta'}, {'n1', 'n2'}]

    def test_ids_without_any_number_are_ordered_by_name(self):
        # Deterministic, whatever the set iteration order of the run.
        first = WorkflowEngine.sort_workflows([{'zeta'}, {'alpha'}, {'mid-3'}])
        assert [sorted(c)[0] for c in first] == ['mid-3', 'alpha', 'zeta']

    def test_extract_subworkflow_keeps_only_internal_edges_and_settings(self):
        engine = WorkflowEngine(
            _wf(
                [_node('node-1', platform='zhihu'), _node('node-2', 'output', operation='s'), _node('node-7')],
                [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-7', 'to': 'node-1'}],
                settings={'parallel': True},
            ),
            executor='exec',
        )
        sub = engine.extract_subworkflow({'node-1', 'node-2'})
        assert isinstance(sub, WorkflowEngine)
        assert sorted(sub.nodes) == ['node-1', 'node-2']
        assert sub.connections == [{'from': 'node-1', 'to': 'node-2'}]
        assert sub.settings == {'parallel': True}
        assert sub.executor == 'exec'

    def test_extract_subworkflow_follows_the_canvas_order_not_the_set(self):
        """A component is handed in as a SET, whose iteration order follows string hashing,
        so building the sub-node list from the set made the component's node order (and hence
        which ``name`` node came first, and a serial run's ``workflow_name``) vary with
        PYTHONHASHSEED. The parent's own node order is the only stable one."""
        engine = WorkflowEngine(
            _wf([_node('node-3'), _node('node-1'), _node('node-2')], []),
            executor='exec',
        )
        sub = engine.extract_subworkflow({'node-2', 'node-3', 'node-1'})
        assert list(sub.nodes) == ['node-3', 'node-1', 'node-2'], 'the canvas order must win, not the set'

    def test_extract_subworkflow_drops_unknown_member_ids(self):
        # A wire to a deleted node no longer joins the component at all (naming an id
        # the canvas does not hold is how the ordering was once told there was a
        # cycle), so the component is only the node that exists and extraction has
        # nothing to filter — which is why both answers stay one rule.
        engine = WorkflowEngine(_wf([_node('node-1')], [{'from': 'node-1', 'to': 'node-2'}]))
        component = engine.find_workflows()[0]
        assert component == {'node-1'}
        assert list(engine.extract_subworkflow(component).nodes) == ['node-1']
        # The dangling wire itself is still reported, by validate().
        assert any('node-2' in error for error in engine.validate()), engine.validate()


# ─── validate ──────────────────────────────────────────────────────────


class TestValidate:
    def test_a_wired_workflow_is_accepted(self):
        wf = _wf(
            [
                _node('node-1', platform='zhihu'),
                _node('node-2', 'analysis', params={'operation': 'emotion'}),
                _node('node-3', 'output', operation='csv'),
            ],
            [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'node-3'}],
        )
        assert WorkflowEngine(wf).validate() == []

    def test_a_sentence_in_params_is_read_safely(self, en):
        """A hand-edited/AI-written node whose params are a sentence (not an object) used to raise
        AttributeError inside validate_detailed, turning a diagnostics call into an HTML 500."""
        wf = _wf([_node('node-1', platform='zhihu', params='去重，按评论内容')], [])
        errors = WorkflowEngine(wf).validate()
        assert errors and isinstance(errors, list)
        assert 'keyword' in ' '.join(errors), errors

    def test_blank_keyword_counts_as_missing(self, en):
        wf = _wf([_node('node-1', platform='zhihu', params={'keyword': '   '})], [])
        errors = WorkflowEngine(wf).validate()
        assert len(errors) == 1
        assert 'the required field keyword is empty' in errors[0]
        # The node is named by its type label + id, not a bare 'node-1'.
        assert 'Data Source #node-1' in errors[0]

    def test_platform_may_come_from_params(self, en):
        wf = _wf([_node('node-1', params={'platform': 'weibo', 'keyword': 'kw'})], [])
        assert WorkflowEngine(wf).validate() == []

    def test_a_stored_account_is_accepted_and_a_missing_one_named(self, en, tmp_path, monkeypatch):
        """账号's real options live on disk, not in the matrix: validation asks whether
        the account this node names can carry a session RIGHT NOW.

        A name with no file is refused, and so is the default account when no default
        file exists — the case that used to pass validation and then crawl a login wall
        into an empty table, reporting a completed run that collected nothing. Nothing
        may quietly borrow another account's session either, which is what "blank means
        whatever is here" would have done.
        """
        from core import config as config_module
        from sessions.cookies import CookieManager

        jar = str(tmp_path / 'cookies')
        monkeypatch.setattr(config_module.Config, 'COOKIE_DIR', jar)
        # The question here is the FILE. A profile that is still holding a session is a
        # second, legitimate way to answer "is a login here" — the case below it — so this
        # test switches that half off rather than trusting whatever marker the shared
        # profile root happens to hold.
        from sessions import profiles

        monkeypatch.setattr(profiles, 'is_enabled', lambda: False)
        CookieManager(jar).save('zhihu', [{'name': 'a', 'value': 'v'}], 'work')

        def _source_with(account):
            return _wf(
                [
                    _node('node-1', platform='zhihu', params={'keyword': '三亚', 'account': account}),
                    _node('node-2', 'output', operation='csv'),
                ],
                [{'from': 'node-1', 'to': 'node-2'}],
            )

        # The account that has a file validates clean, named or not.
        assert WorkflowEngine(_source_with('work')).validate() == []
        errors = WorkflowEngine(_source_with('ghost')).validate()
        assert len(errors) == 1, errors
        assert 'ghost' in errors[0], errors
        assert 'account' in errors[0], 'the refusal must name the FIELD, not just the value'
        # Blank is the DEFAULT ACCOUNT, an account with a file of its own — and here it
        # has none, so the node names a login this machine cannot produce.
        errors = WorkflowEngine(_source_with('')).validate()
        assert len(errors) == 1, errors
        assert 'default account' in errors[0], errors
        assert 'Zhihu' in errors[0], 'the refusal names the platform it has no login for'
        # Save the default login and the very same canvas is accepted: this is a question
        # about the machine's state, not about the node's shape.
        CookieManager(jar).save('zhihu', [{'name': 'a', 'value': 'v'}])
        assert WorkflowEngine(_source_with('')).validate() == []
        # A mode the matrix says needs no session is never asked (WeChat's article list,
        # weibo's 热搜 board): refusing those is how a crawlable platform got blocked.
        wf = _wf([_node('node-1', params={'platform': 'weibo', 'mode': 'hot'})], [])
        assert WorkflowEngine(wf).validate() == []

    def test_a_profile_still_holding_its_login_is_a_session(self, en, tmp_path, monkeypatch):
        """Deleting the cookie file does not log a browser profile out.

        ``has_session_to_test`` also answers for a profile that was planted once and is
        never re-planted, so a node whose snapshot was removed still has a way in — and
        refusing it would be the validator contradicting the crawler.
        """
        from core import config as config_module
        from sessions import profiles

        monkeypatch.setattr(config_module.Config, 'COOKIE_DIR', str(tmp_path / 'cookies'))
        monkeypatch.setattr(profiles, 'is_enabled', lambda: True)
        monkeypatch.setattr(profiles, 'is_used', lambda platform, account='': True)
        wf = _wf([_node('node-1', platform='zhihu', params={'keyword': '三亚', 'account': 'work'})], [])
        assert WorkflowEngine(wf).validate() == []

    def test_a_comment_node_names_the_account_it_cannot_use(self, en, tmp_path, monkeypatch):
        """Comment links are always logged-in crawls, and one node walks several feeds
        with the single account on its form — so each platform its own links name is
        asked, and a missing login is refused once per platform rather than crawled into."""
        from core import config as config_module
        from sessions.cookies import CookieManager

        jar = str(tmp_path / 'cookies')
        monkeypatch.setattr(config_module.Config, 'COOKIE_DIR', jar)
        CookieManager(jar).save('zhihu', [{'name': 'a', 'value': 'v'}])

        def _comment(urls):
            return _wf([_node('node-1', 'comment', params={'urls': urls})], [])

        assert WorkflowEngine(_comment('https://www.zhihu.com/question/1')).validate() == []
        errors = WorkflowEngine(_comment('https://www.zhihu.com/question/1\nhttps://x.com/a/status/1')).validate()
        assert len(errors) == 1, errors
        assert 'X' in errors[0] and 'zhihu' not in errors[0], errors

    def test_a_wire_to_a_missing_node_is_named_not_called_a_cycle(self, en):
        """A dangling endpoint used to be reported as a cycle with an empty node list.

        The ghost id entered the in-degree table, so the ordering placed more ids than
        ``self.nodes`` holds and the cycle branch printed the difference — which is the
        empty set. The user was told to hunt a loop that does not exist, in a sentence
        whose own slot was blank.
        """
        ghost = _wf([_node('node-1', 'upload', params={'dataset_id': 'd1'})], [{'from': 'node-1', 'to': 'ghost'}])
        engine = WorkflowEngine(ghost)
        assert engine.topological_sort() == ['node-1'], 'a dangling wire must not upset the ordering'
        errors = engine.validate()
        assert len(errors) == 1, errors
        assert 'ghost' in errors[0] and 'node-1' in errors[0], errors
        assert 'cycle' not in errors[0], 'a missing node is not a loop'

    def test_a_real_cycle_is_still_a_cycle_and_still_named(self, en):
        """The guard above must not swallow the case it was not written for."""
        looped = _wf([_node('node-1', 'upload', params={'dataset_id': 'd1'})], [{'from': 'node-1', 'to': 'node-1'}])
        engine = WorkflowEngine(looped)
        errors = engine.validate()
        assert any('cycle' in error and 'node-1' in error for error in errors), errors

    def test_an_empty_canvas_is_refused_not_completed(self, en):
        """Zero nodes has no cycle, no missing field and nothing to report.

        Validation therefore said nothing, the worker found 0 workflows, ran none, and
        the run closed as ``completed`` with “0/0 个节点完成” and a 已完成 toast —
        the exact phrasing a refused definition is pinned (elsewhere in this file) never
        to use. The browser gates this canvas; the backend must too, because a
        hand-edited file reaches it directly.
        """
        assert WorkflowEngine(_wf([], [])).validate() == [t('engine.empty_canvas')]

    def test_a_mode_the_platform_does_not_offer_is_named_as_such(self, en):
        """The matrix lookup falls back to the platform's first mode so old canvases
        still render — which used to mean a node asking for a mode that never existed
        was validated as a keyword search. The user then read “缺少关键词” for a
        field the panel never showed them, or worse, the wrong crawl ran.

        The made-up key is deliberate: a real mode another platform owns (``author``
        on 微博 until #80 shipped it, say) would make this test's premise rot, while
        an unknown key refuses the one thing validation must always refuse.

        The refusal is scoped to platforms that offer a choice; a single-mode
        platform has nothing to be confused with, and its stale keys are history
        (see the WeChat case in TestValidateUsesLabels).
        """
        wf = _wf([_node('node-1', params={'platform': 'weibo', 'keyword': 'kw', 'mode': 'timeline'})], [])
        errors = WorkflowEngine(wf).validate()
        assert len(errors) == 1
        assert 'no such collection mode' in errors[0]
        assert 'Data Source #node-1' in errors[0] and 'Weibo' in errors[0]
        assert '(weibo' not in errors[0], 'the refusal named the storage key at the user'
        assert 'keyword is empty' not in errors[0]

    def test_a_canvas_that_names_no_mode_keeps_working(self, en):
        """The fallback is for nodes saved before the mode selector existed: an
        empty mode is not a mistake, so it must validate as the platform's own
        default (keyword) and not be refused."""
        wf = _wf([_node('node-1', params={'platform': 'weibo', 'keyword': 'kw', 'mode': ''})], [])
        assert WorkflowEngine(wf).validate() == []

    def test_a_board_the_platform_does_not_offer_is_refused_by_that_value(self, en):
        """``board`` is a select, and the crawler reads it as one comparison:
        ``== 'ranking'`` else 热门. A value that is not on the list therefore did not
        choose the board it names — it chose the *other* one, silently, and the run
        recorded the crawl the node did not ask for.

        The panel cannot send such a value (it builds its options from the matrix), so
        this is the hand-written / externally generated workflow file the engine is the
        last place able to stop.
        """
        wf = _wf([_node('node-1', params={'platform': 'bilibili', 'collect': 'hot', 'board': 'Popular'})], [])
        errors = WorkflowEngine(wf).validate()
        assert len(errors) == 1, errors
        assert 'Popular' in errors[0] and 'board' in errors[0], errors
        assert 'Data Source #node-1' in errors[0]
        assert '(bilibili' not in errors[0], 'the refusal named the storage key at the user'

    @pytest.mark.parametrize('blank', [None, '', '   '])
    def test_a_board_nobody_chose_validates_as_the_default_board(self, en, blank):
        params = {'platform': 'bilibili', 'collect': 'hot'}
        if blank is not None:
            params['board'] = blank
        assert WorkflowEngine(_wf([_node('node-1', params=params)], [])).validate() == []

    def test_the_file_format_is_refused_because_it_decides_what_hits_disk(self, en):
        """Every reader of ``format`` asks ``== 'json'``, so 'JSON' or 'xlsx' wrote CSV
        under a name that said the other thing."""
        wf = _wf([_node('node-1', params={'platform': 'zhihu', 'keyword': 'kw', 'format': 'xlsx'})], [])
        errors = WorkflowEngine(wf).validate()
        assert len(errors) == 1, errors
        assert 'xlsx' in errors[0] and 'format' in errors[0], errors

    def test_a_key_the_selected_mode_does_not_declare_is_not_called_a_mistake(self, en):
        """A stale ``board`` is normal: the panel leaves the other platform's fields in
        ``params`` when the node switches. Refusing it would break saved canvases over
        a key nothing reads."""
        wf = _wf([_node('node-1', params={'platform': 'weibo', 'keyword': 'kw', 'board': 'ranking'})], [])
        assert WorkflowEngine(wf).validate() == []

    def test_a_mistake_in_a_select_and_a_missing_field_are_two_lines(self, en):
        """One failure, one line — and both are the node's own problems, so the user
        gets both fields to go back to rather than only the first one found."""
        wf = _wf([_node('node-1', params={'platform': 'zhihu', 'keyword': '  ', 'format': 'nope'})], [])
        errors = WorkflowEngine(wf).validate()
        assert len(errors) == 2, errors
        assert any('keyword' in line for line in errors), errors
        assert any('nope' in line for line in errors), errors

    def test_a_cycle_is_fatal_and_names_the_nodes_in_it(self, en):
        conns = [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'node-1'}]
        nodes = [_node('node-1', platform='zhihu'), _node('node-2', 'output', operation='csv')]
        errors = WorkflowEngine(_wf(nodes, conns)).validate()
        # Two lines, both true: the loop, and the posts source that the output node
        # wires into — a keyword crawl behind a wired table is the same lie the feed
        # gate refuses everywhere else (one keypress says all the canvas's problems).
        assert len(errors) == 2, errors
        # Used to be one untranslated English exclamation with no node in it,
        # while every other validation message named its node in the console's
        # language — the loop is drawn on the canvas, so the message can point.
        cycle = next(e for e in errors if 'cycle' in e)
        assert 'Data Source #node-1' in cycle and 'Output #node-2' in cycle
        assert any('cannot be fed from an upstream table' in e for e in errors), errors

    def test_name_node_must_lead_and_have_a_downstream(self, en):
        wf = _wf(
            [_node('node-1', 'name', params={'workflow_name': '周报'}), _node('node-2', 'output', operation='s')],
            [{'from': 'node-2', 'to': 'node-1'}],
        )
        errors = WorkflowEngine(wf).validate()
        assert any('name node must lead' in e for e in errors)
        assert any('must connect to a downstream node' in e for e in errors)

    @pytest.mark.parametrize(
        'node, expected',
        [
            (_node('node-1', params={}), 'source node has no platform'),
            (_node('node-1', params={'keyword': ''}), 'source node has no platform'),
            (_node('node-1', platform='zhihu', params={}), 'the required field keyword is empty'),
            (_node('node-1', platform='wechat', params={}), 'the required field article URLs is empty'),
            (_node('node-1', 'upload', params={}), 'upload node has no file selected'),
            (_node('node-1', 'process', operation=''), 'process node has no operation'),
            (_node('node-1', 'output', operation=''), 'output node has no operation'),
            (_node('node-1', 'analysis', params={}), 'analysis node has no operation/steps configured'),
            (_node('node-1', 'tokenize', params={}), 'tokenize node is missing its text column'),
            (_node('node-1', 'visualize', params={}), 'the bar is missing the required field "x_field"'),
            (_node('node-1', 'name', params={'workflow_name': ' '}), 'the name node needs a workflow name'),
        ],
    )
    def test_each_misconfiguration_names_its_node(self, en, node, expected):
        errors = WorkflowEngine(_wf([node], [])).validate()
        assert any(expected in e for e in errors), errors
        assert all('#node-1' in e for e in errors)

    def test_wechat_source_is_satisfied_by_urls_only(self, en):
        node = _node('node-1', platform='wechat', params={'urls': 'https://mp.weixin.qq.com/s/abc'})
        assert WorkflowEngine(_wf([node], [])).validate() == []

    def test_an_operation_written_only_in_params_is_still_a_configured_node(self, en):
        """The canvas writes ``operation`` twice — on the node and in its params —
        and every executor reads either. Validation that looked only at the node
        refused a hand-edited file the runner would have executed fine, so the
        strictness had no counterpart in the behaviour it was guarding."""
        process = {'id': 'node-1', 'type': 'process', 'params': {'operation': 'clean', 'text_column': '正文'}}
        output = {'id': 'node-2', 'type': 'output', 'params': {'operation': 'save', 'filename': 'a.csv'}}
        # Wired, because the question here is where ``operation`` was WRITTEN — not whether
        # the canvas has a shape. A save node with nothing upstream is refused for its own
        # reason (there is no table to save), and leaving that wire out made this test fail
        # on a rule it was never about.
        assert WorkflowEngine(_wf([process, output], [{'from': 'node-1', 'to': 'node-2'}])).validate() == []

    def test_an_operation_written_only_on_the_node_is_still_a_configured_analysis(self, en):
        """The mirror case, and the one the analysis branch missed: its executor
        reads `node['operation']` first, so a file carrying only that field runs —
        refusing it there while accepting it for process and output was an
        inconsistency in the gate, not a guard."""
        analysis = {'id': 'node-1', 'type': 'analysis', 'operation': 'select_columns', 'params': {'columns': 'a'}}
        assert WorkflowEngine(_wf([analysis], [])).validate() == []

    def test_analysis_accepts_a_step_list(self, en):
        node = _node('node-1', 'analysis', params={'steps': [{'op': 'drop_null'}]})
        assert WorkflowEngine(_wf([node], [])).validate() == []

    def test_visualize_needs_x_field(self, en):
        node = _node('node-1', 'visualize', params={'chart_type': 'bar'})
        errors = WorkflowEngine(_wf([node], [])).validate()
        assert errors == ['Node Visualize #node-1: the bar is missing the required field "x_field"']

    def test_visualize_without_a_chart_type_draws_the_declared_default(self, en):
        """A blank ``chart_type`` is the manifest's default (bar), which the executor has always
        used; the only refusal left is the box that default still needs."""
        node = _node('node-1', 'visualize', params={})
        errors = WorkflowEngine(_wf([node], [])).validate()
        assert errors == ['Node Visualize #node-1: the bar is missing the required field "x_field"']

    def test_a_known_type_with_no_field_to_check_passes_silently(self, en):
        # ``resume`` is a real node type but validate() has no per-field rule for it; the gate must
        # not invent one. (An *unknown* type is the opposite case — refused by name just below.)
        assert WorkflowEngine(_wf([_node('node-1', 'resume', params={})], [])).validate() == []

    @pytest.mark.parametrize('ntype', ['unknown', 'clean', ''])
    def test_an_unknown_node_type_is_refused_by_name(self, en, ntype):
        """A hand-edited canvas can name a node anything.

        A type with no executor used to pass validation silently, fall through ``execute_node`` to
        an empty table, and settle the node DONE on nothing measured — the silent completion AGENTS.md
        forbids. validate now refuses it by name, before the run is paid for.
        """
        errors = WorkflowEngine(_wf([_node('node-1', ntype, params={})], [])).validate()
        assert len(errors) == 1, errors
        assert 'node-1' in errors[0], errors

    def test_every_node_is_checked(self, en):
        nodes = [
            _node('node-1', params={}),
            _node('node-2', 'upload', params={}),
            _node('node-3', 'process', operation=''),
        ]
        errors = WorkflowEngine(_wf(nodes, [])).validate()
        assert len(errors) == 3
        # Every message names its own node — type label plus the id suffix.
        assert sorted(e.split('#')[-1].split(':')[0].strip() for e in errors) == ['node-1', 'node-2', 'node-3']
        assert all(e.startswith('Node ') for e in errors)

    def test_messages_are_rendered_in_the_active_language(self):
        # The language is process state another test (or a request handler) may
        # have moved, so both renderings are pinned here rather than assumed.
        nodes = [_node('node-1', params={})]
        previous = get_lang()
        try:
            set_lang('zh')
            zh = WorkflowEngine(_wf(nodes, [])).validate()
            set_lang('en')
            en = WorkflowEngine(_wf(nodes, [])).validate()
        finally:
            set_lang(previous)
        assert zh != en
        assert '没有选择平台' in zh[0]


class TestNodeLabel:
    def test_a_titled_node_reads_as_its_name_plus_id(self):
        assert node_label({'title': '知乎采集'}, 'node-7') == '知乎采集 #node-7'

    def test_title_is_stripped(self):
        assert node_label({'title': '  清洗  '}, 'node-1') == '清洗 #node-1'

    def test_untitled_node_falls_back_to_the_type_label(self, en):
        # No title (older saved workflows dropped it) still reads as the
        # type's label, not a bare id — 'Data Source #node-3' beats 'node-3'.
        assert node_label({'type': 'source'}, 'node-3') == 'Data Source #node-3'

    def test_no_title_and_no_known_type_still_reads_as_the_id(self):
        assert node_label({}, 'node-3') == 'node-3'
        assert node_label(None, 'node-3') == 'node-3'
        assert node_label({'type': 'not-a-real-type'}, 'node-3') == 'node-3'

    def test_a_title_equal_to_the_id_is_not_doubled(self):
        # A saved workflow that stored the raw id as the title must not read
        # "node-1 #node-1" — one honest label, not the same token twice.
        assert node_label({'title': 'node-1'}, 'node-1') == 'node-1'


class TestValidateUsesLabels:
    def test_a_renamed_node_is_named_in_the_error(self, en):
        node = _node('node-2', params={})
        node['title'] = '微博抓取'
        errors = WorkflowEngine(_wf([node], [])).validate()
        assert '微博抓取 #node-2' in errors[0]

    def test_source_comments_mode_needs_urls_not_keyword(self, en):
        node = {
            'id': 'node-1',
            'type': 'source',
            'title': '评论抓取',
            'params': {'platform': 'zhihu', 'collect': 'comments', 'urls': ''},
        }
        errors = WorkflowEngine(_wf([node], [])).validate()
        assert any('the required field article URLs is empty' in e for e in errors)
        # A keyword must NOT be demanded once comments mode is chosen.
        assert not any('keyword' in e for e in errors)

    def test_source_comments_mode_is_satisfied_by_urls(self):
        node = {
            'id': 'node-1',
            'type': 'source',
            'params': {'platform': 'zhihu', 'collect': 'comments', 'urls': 'https://www.zhihu.com/question/1'},
        }
        assert WorkflowEngine(_wf([node], [])).validate() == []

    def test_comments_mode_flags_links_of_a_foreign_platform(self, en):
        # The platform select binds the node to ONE site — a weibo link under
        # zhihu (and an unknown domain) must be named before the run, exactly
        # like the JS pre-run validation and the crawl-time filter agree.
        node = {
            'id': 'node-1',
            'type': 'source',
            'params': {
                'platform': 'zhihu',
                'collect': 'comments',
                'urls': 'https://www.zhihu.com/question/1\nhttps://weibo.com/123/AbC\nhttps://example.com/x',
            },
        }
        errors = WorkflowEngine(_wf([node], [])).validate()
        assert any('2 link(s) do not match the selected platform (Zhihu)' in e for e in errors)

    def test_a_platform_that_takes_names_accepts_a_line_that_is_not_a_link(self, en, monkeypatch):
        # 红果's comment crawl runs inside the desktop client, whose boards answer to a
        # title. The rule that refuses a foreign domain must not read a 剧名 as a broken
        # link — while a line that IS a link still has to belong to the chosen platform.
        # This case is about the URL/name grammar, not the host's Windows-desktop gate.
        import capabilities.registry as capabilities

        monkeypatch.setattr(capabilities, 'mode_blocker', lambda *_args, **_kwargs: '')
        # The corpus is the SAME four lines the browser's validator is driven with in
        # test_frontend_js.py, so the panel, this validation and the executor's router are
        # asked one question with one spelling of it (capabilities.registry.is_url_cell).
        names = {
            'id': 'node-1',
            'type': 'source',
            'params': {
                'platform': 'hongguo',
                'collect': 'comments',
                'urls': '聚宝仙盆之杂灵根才是真BOSS\n繁花\n我在八零年代？第=集',
            },
        }
        assert WorkflowEngine(_wf([names], [])).validate() == []
        mixed = dict(names, params=dict(names['params'], urls='聚宝仙盆之杂灵根才是真BOSS\nhttps://weibo.com/1/AbC'))
        errors = WorkflowEngine(_wf([mixed], [])).validate()
        assert any('1 link(s) do not match the selected platform' in e for e in errors)

    def test_wechat_node_reads_a_stale_comments_flag_as_article_crawl(self, en):
        # WeChat has no comment adapter, so its entry in the matrix carries a
        # single mode: a stale collect='comments' left in an old file resolves to
        # that mode and validates as the URL-driven crawl it really is.
        node = {
            'id': 'node-1',
            'type': 'source',
            'params': {'platform': 'wechat', 'collect': 'comments', 'urls': 'https://mp.weixin.qq.com/s/abc'},
        }
        assert WorkflowEngine(_wf([node], [])).validate() == []
        empty = {
            'id': 'node-1',
            'type': 'source',
            'params': {'platform': 'wechat', 'collect': 'comments', 'urls': ''},
        }
        errors = WorkflowEngine(_wf([empty], [])).validate()
        assert any('the required field article URLs is empty' in e for e in errors)
        assert not any('comments' in e for e in errors), 'wechat must not be routed through the comment engine'


class TestFeedValidation:
    """A wired table and a feedable form must agree — every mismatch named.

    The executor would happily crawl the pasted list behind a wire (it always did),
    which is why validation, not the executor, owns the four shapes: fed (clean),
    wired-but-no-column, column-but-no-wire, wire-into-a-form-that-cannot-take-it.
    A name node's wire is NOT data — that distinction is what keeps the canvas's
    oldest labelling pattern from being refused as a half-fed source.
    """

    @staticmethod
    def _upload(nid='node-1'):
        return {'id': nid, 'type': 'upload', 'params': {'dataset_id': 'ds-1', 'dataset_name': 'links.csv'}}

    @staticmethod
    def _comments_source(nid='node-2', **params):
        base = {'platform': 'zhihu', 'collect': 'comments', 'urls': '', 'input_column': '链接'}
        base.update(params)
        return {'id': nid, 'type': 'source', 'params': base}

    def test_a_fed_comments_source_validates_without_pasted_links(self):
        wf = _wf([self._upload(), self._comments_source()], [{'from': 'node-1', 'to': 'node-2'}])
        assert WorkflowEngine(wf).validate() == []

    def test_a_wired_source_that_named_no_column_is_refused_by_name(self, en):
        wf = _wf(
            [self._upload(), self._comments_source(input_column='')],
            [{'from': 'node-1', 'to': 'node-2'}],
        )
        errors = WorkflowEngine(wf).validate()
        # Exactly one line, naming the column box — the pasted textarea must NOT also
        # be demanded behind a wire, or one mistake answers twice with two different
        # repairs ("paste links" contradicts "name the column").
        assert len(errors) == 1, errors
        assert 'upstream table is wired in but no column was named' in errors[0]
        assert 'article URLs' in errors[0]

    def test_a_column_named_without_a_wired_table_is_refused_by_name(self, en):
        wf = _wf([self._comments_source()], [])
        errors = WorkflowEngine(wf).validate()
        assert any('a fed column is named but this node has no data input' in e for e in errors)
        # and the pasted box is still required when nothing feeds it
        assert any('the required field article URLs is empty' in e for e in errors)

    def test_a_form_that_cannot_be_fed_refuses_the_wire_by_name(self, en):
        posts = {'id': 'node-2', 'type': 'source', 'params': {'platform': 'zhihu', 'keyword': '三亚'}}
        wf = _wf([self._upload(), posts], [{'from': 'node-1', 'to': 'node-2'}])
        errors = WorkflowEngine(wf).validate()
        assert len(errors) == 1, errors
        assert 'cannot be fed from an upstream table' in errors[0]

    def test_a_name_wire_is_not_a_data_input(self, en):
        # The labelling pattern this canvas has always had: name → source. If "any
        # wire" counted as a feed, every labelled workflow would suddenly need a
        # column for a table that carries no rows at all.
        name = {'id': 'node-1', 'type': 'name', 'params': {'workflow_name': '标注'}}
        posts = {'id': 'node-2', 'type': 'source', 'params': {'platform': 'zhihu', 'keyword': '三亚'}}
        wf = _wf([name, posts], [{'from': 'node-1', 'to': 'node-2'}])
        assert WorkflowEngine(wf).validate() == []

    def test_a_fed_field_skips_the_design_time_ownership_check(self, en):
        # The parent's column content is unknown now; the comment engine's runtime
        # filter names foreign links per article. Refusing "weibo.com" here would be
        # a second opinion about a table validation cannot see.
        wf = _wf(
            [self._upload(), self._comments_source(urls='https://weibo.com/123/AbC')],
            [{'from': 'node-1', 'to': 'node-2'}],
        )
        errors = WorkflowEngine(wf).validate()
        assert errors == [], errors

    def test_disabling_the_feed_parent_starves_the_fed_source(self, en):
        # Disabled means absent: with its only parent gone the fed source is dropped
        # by the cascade too — it neither runs nor complains about a table nobody is
        # producing. The healthy workflow beside it stays valid and unburdened, which
        # is what keeps this from just reading as an empty canvas.
        healthy = {'id': 'node-3', 'type': 'source', 'params': {'platform': 'weibo', 'keyword': '三亚'}}
        wf = _wf(
            [
                dict(self._upload(), params={**self._upload()['params'], 'enabled': False}),
                self._comments_source(),
                healthy,
            ],
            [{'from': 'node-1', 'to': 'node-2'}],
        )
        assert WorkflowEngine(wf).validate() == []


# ─── disabled nodes are as-if-absent ───────────────────────────────────


class TestDisabledNodesAreAbsent:
    """A disabled node — by its own switch or by its type — is not on the canvas.

    The whole point of the feature is that 关闭 a node does the same thing the graph
    sees as deleting it: it, its wires, and anything that only connected through it
    vanish from validation, ordering and components. The example the user gave is the
    load-bearing one — a name node whose only downstream is disabled — so it is pinned
    here directly.
    """

    def test_a_disabled_node_and_its_wires_are_not_on_the_canvas(self, en):
        # node-2 is switched off, so node-1→node-2→node-3 loses the middle box AND the wire
        # into node-3; node-3 is left with no way in and starves with it. node-1 has no
        # upstream of its own, so it stays.
        wf = _wf(
            [
                _node('node-1', platform='zhihu'),
                _node('node-2', 'output', operation='csv', params={'enabled': False}),
                _node('node-3', 'analysis', params={'operation': 'emotion'}),
            ],
            [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'node-3'}],
        )
        engine = WorkflowEngine(wf)
        assert sorted(engine.nodes) == ['node-1'], 'the disabled box and the box it starved are both gone'
        assert engine.connections == [], 'every wire that touched a removed node is gone'
        assert engine.validate() == []

    def test_a_node_survives_if_any_upstream_is_live(self, en):
        """Fan-in is not starvation: a join fed by two sources keeps working on the one live
        branch. Disabling a single upstream must not take the consumer with it.
        """
        wf = _wf(
            [
                _node('node-1', platform='zhihu', params={'enabled': False}),
                _node('node-2', 'upload', params={'dataset_id': 'd1'}),
                _node('node-3', 'analysis', params={'operation': 'emotion'}),
            ],
            [{'from': 'node-1', 'to': 'node-3'}, {'from': 'node-2', 'to': 'node-3'}],
        )
        engine = WorkflowEngine(wf)
        assert 'node-1' not in engine.nodes, 'the disabled source is gone'
        assert 'node-3' in engine.nodes, 'the join keeps its live input from node-2'

    def test_a_node_starves_only_when_every_upstream_is_gone(self, en):
        # Now both inputs are gone: node-3 has no way in left and is dropped too.
        wf = _wf(
            [
                _node('node-1', platform='zhihu', params={'enabled': False}),
                _node('node-2', 'upload', params={'dataset_id': 'd1', 'enabled': False}),
                _node('node-3', 'analysis', params={'operation': 'emotion'}),
            ],
            [{'from': 'node-1', 'to': 'node-3'}, {'from': 'node-2', 'to': 'node-3'}],
        )
        assert sorted(WorkflowEngine(wf).nodes) == [], 'with every input off, the join starves'

    def test_a_name_node_whose_only_downstream_is_disabled_is_refused(self, en):
        wf = _wf(
            [
                _node('node-1', 'name', params={'workflow_name': '周报'}),
                _node('node-2', 'output', operation='csv', params={'enabled': False}),
            ],
            [{'from': 'node-1', 'to': 'node-2'}],
        )
        engine = WorkflowEngine(wf)
        assert sorted(engine.nodes) == ['node-1']
        assert engine.connections == []
        assert any('must connect to a downstream node' in e for e in engine.validate()), engine.validate()

    def test_disabling_a_node_type_removes_every_node_of_that_type(self, en):
        # node-2 is an independent upload (no upstream), so only the type switch removes node-1;
        # node-2 stays, proving the type-level off does not depend on the starvation rule.
        wf = _wf(
            [_node('node-1', platform='zhihu'), _node('node-2', 'upload', params={'dataset_id': 'd1'})],
            [],
            settings={'disabledTypes': ['source']},
        )
        engine = WorkflowEngine(wf)
        assert sorted(engine.nodes) == ['node-2'], 'every source node is gone when its type is off'
        assert engine.connections == []

    def test_a_node_with_no_enabled_key_is_enabled(self, en):
        # Absence must read as the default (on), never coerce a missing flag to False.
        assert 'node-1' in WorkflowEngine(_wf([_node('node-1')], [])).nodes

    def test_re_enabling_a_node_returns_it_to_the_canvas(self, en):
        disabled = _node('node-2', 'output', operation='csv', params={'enabled': False})
        wf = _wf([_node('node-1', platform='zhihu'), disabled], [{'from': 'node-1', 'to': 'node-2'}])
        assert 'node-2' not in WorkflowEngine(wf).nodes
        disabled['params']['enabled'] = True
        assert 'node-2' in WorkflowEngine(wf).nodes

    def test_the_full_canvas_is_kept_for_naming_skips(self, en):
        wf = _wf(
            [
                _node('node-1', 'name', params={'workflow_name': '跑'}),
                _node('node-2', 'output', operation='csv'),
                _node('node-3', 'name', params={'workflow_name': '不跑', 'enabled': False}),
                _node('node-4', 'analysis', params={'operation': 'emotion', 'enabled': False}),
            ],
            [{'from': 'node-3', 'to': 'node-4'}],
        )
        engine = WorkflowEngine(wf)
        assert sorted(engine.all_nodes) == ['node-1', 'node-2', 'node-3', 'node-4']
        assert sorted(engine.nodes) == ['node-1', 'node-2']
        assert sorted(n['id'] for n in engine.effective_workflow_dict()['nodes']) == ['node-1', 'node-2']

    def test_an_all_disabled_canvas_is_refused_as_empty(self, en):
        # Nothing enabled is, to the engine, an empty canvas — and 0 nodes must refuse,
        # not "complete" (the same rule test_an_empty_canvas_is_refused_not_completed pins).
        wf = _wf([_node('node-1', params={'enabled': False})], [])
        assert WorkflowEngine(wf).validate() == [t('engine.empty_canvas')]


class TestEffectiveWorkflowHelper:
    def test_drops_disabled_nodes_and_their_wires_without_mutating_the_input(self):
        wf = _wf(
            [_node('node-1', platform='zhihu'), _node('node-2', 'output', operation='csv', params={'enabled': False})],
            [{'from': 'node-1', 'to': 'node-2'}],
        )
        eff = effective_workflow(wf)
        assert sorted(n['id'] for n in eff['nodes']) == ['node-1']
        assert eff['connections'] == []
        # The caller's dict is untouched — the run record still needs the disabled nodes.
        assert len(wf['nodes']) == 2 and len(wf['connections']) == 1

    def test_is_effectively_enabled_reads_the_switch_and_the_type_set(self):
        on = {'type': 'source', 'params': {}}
        off = {'type': 'source', 'params': {'enabled': False}}
        assert is_effectively_enabled(on, set()) is True
        assert is_effectively_enabled(off, set()) is False
        assert is_effectively_enabled(on, {'source'}) is False
        assert is_effectively_enabled(off, {'analysis'}) is False


# ─── compile node + PDF output validation ────────────────────────────────


def _viz(nid='v', **params):
    p = {'chart_type': 'bar', 'x_field': 'a', 'y_field': 'b'}
    p.update(params)
    return _node(nid, 'visualize', params=p)


def _compile(nid='c'):
    return _node(nid, 'compile', params={})


def _output(nid='o', **params):
    p = {'operation': 'save', 'format': 'csv', 'filename': 'x.csv'}
    p.update(params)
    return _node(nid, 'output', params=p)


class TestCompileAndPdfValidation:
    def test_a_compile_with_no_upstream_is_refused(self, en):
        errors = WorkflowEngine(_wf([_compile()], [])).validate()
        assert any('has no incoming connection' in e for e in errors), errors

    def test_a_compile_fed_by_a_non_visualize_is_refused(self, en):
        nodes = [_node('p', 'process', params={'operation': 'clean'}), _compile()]
        conns = [{'from': 'p', 'to': 'c'}]
        errors = WorkflowEngine(_wf(nodes, conns)).validate()
        assert any('only accepts a visualize' in e for e in errors), errors

    def test_a_compile_fed_by_a_chart_with_both_boxes_off_is_refused(self, en):
        nodes = [_viz(emit_latex=False, emit_latex_table=False), _compile()]
        conns = [{'from': 'v', 'to': 'c'}]
        errors = WorkflowEngine(_wf(nodes, conns)).validate()
        assert any('neither the LaTeX figure' in e for e in errors), errors

    def test_a_compile_fed_by_a_chart_that_emits_latex_is_clean(self, en):
        nodes = [_viz(), _compile()]
        conns = [{'from': 'v', 'to': 'c'}]
        errors = WorkflowEngine(_wf(nodes, conns)).validate()
        assert not any('compile node' in e or 'only accepts a visualize' in e for e in errors), errors

    def test_a_pdf_output_fed_by_a_chart_is_clean(self, en):
        nodes = [_viz(), _output(format='pdf', filename='x.pdf')]
        conns = [{'from': 'v', 'to': 'o'}]
        errors = WorkflowEngine(_wf(nodes, conns)).validate()
        assert not any('PDF output' in e or 'must be PDF' in e for e in errors), errors

    def test_a_pdf_output_mixed_with_a_table_is_refused(self, en):
        nodes = [_node('p', 'process', params={'operation': 'clean'}), _output(format='pdf', filename='x.pdf')]
        conns = [{'from': 'p', 'to': 'o'}]
        errors = WorkflowEngine(_wf(nodes, conns)).validate()
        assert any('cannot mix with tabular' in e for e in errors), errors

    def test_a_chart_fed_to_a_csv_output_is_told_to_use_pdf(self, en):
        nodes = [_viz(), _output(format='csv', filename='x.csv')]
        conns = [{'from': 'v', 'to': 'o'}]
        errors = WorkflowEngine(_wf(nodes, conns)).validate()
        assert any('format must be PDF' in e for e in errors), errors


class TestTheRunGateReadsASample:
    """The run path validates with the same preflight the browser gate used — but a sample it
    cannot read is no sample, never a refused run."""

    def test_the_sample_is_passed_through(self, monkeypatch):
        from engine import run as run_module
        from services.validation import samples

        monkeypatch.setattr(samples, 'samples_for', lambda _workflow: {'v': [{'X': 1}]})
        assert run_module._preflight_samples({'nodes': [], 'connections': []}) == {'v': [{'X': 1}]}

    def test_an_unreadable_sample_is_not_a_refusal(self, monkeypatch):
        from engine import run as run_module
        from services.validation import samples

        def boom(_workflow):
            raise RuntimeError('store locked')

        monkeypatch.setattr(samples, 'samples_for', boom)
        assert run_module._preflight_samples({'nodes': [], 'connections': []}) == {}


class TestTheRunGateReadsTheColumnContract:
    """A consumer's declared reads are checked against the caller's shape mapping — and an
    unreadable mapping is no mapping, never a refused run."""

    def test_the_columns_are_passed_through(self, monkeypatch):
        from engine import run as run_module
        from services.validation import contracts

        monkeypatch.setattr(contracts, 'columns_for', lambda _workflow: {'u': ['正文']})
        assert run_module._contract_columns({'nodes': [], 'connections': []}) == {'u': ['正文']}

    def test_an_unreadable_contract_is_not_a_refusal(self, monkeypatch):
        from engine import run as run_module
        from services.validation import contracts

        def boom(_workflow):
            raise RuntimeError('store locked')

        monkeypatch.setattr(contracts, 'columns_for', boom)
        assert run_module._contract_columns({'nodes': [], 'connections': []}) == {}

    def test_the_engine_names_a_missing_column(self):
        from services.validation import engine as validation

        nodes = [
            _node('u', 'upload', params={'dataset_id': 'd1'}),
            _node('a', 'analysis', params={'steps': [{'op': 'topic_map', 'column': '正文'}]}),
        ]
        engine = WorkflowEngine(_wf(nodes, [{'from': 'u', 'to': 'a'}]))
        entries = engine.validate_detailed(columns={'u': ['X'], 'a': None})
        found = [entry for entry in entries if entry['code'] == 'engine.missing_column']
        assert found and found[0]['id'] == 'a'
        assert found[0]['severity'] == 'warning', 'the badge names it; the run gate does not refuse it'
        assert '正文' in found[0]['message']
        assert '正文' not in ' '.join(engine.validate(columns={'u': ['X'], 'a': None}))
        assert validation  # the rule body is the shared evaluator

    def test_an_unknown_producer_silences_the_check(self):
        nodes = [
            _node('u', 'upload', params={'dataset_id': 'd1'}),
            _node('a', 'analysis', params={'steps': [{'op': 'topic_map', 'column': '正文'}]}),
        ]
        entries = WorkflowEngine(_wf(nodes, [{'from': 'u', 'to': 'a'}])).validate_detailed(columns={'u': None})
        assert 'engine.missing_column' not in [entry['code'] for entry in entries]
