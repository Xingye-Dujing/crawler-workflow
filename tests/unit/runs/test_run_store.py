"""Tests for the durable checkpoint store behind 断点续跑 (services/runs/store/).

This store is why an interrupted run resumes instead of re-crawling and
re-paying the LLM for rows already produced, so the tests pin down the three
properties the resume feature silently depends on:

- fingerprints that survive a restart *and* a server upgrade in place
  (stable identity ⇒ the resume banner finds the run it offers),
- staleness rules (changed definition ⇒ stored rows are dropped, unchanged ⇒
  kept),
- dedupe + caps (a resumed crawl never double-collects; a runaway cannot fill
  the disk).
"""

import threading

import pytest
from core.config import Config

from services.runs.store import (
    NODE_DONE,
    NODE_FAILED,
    NODE_PARTIAL,
    NODE_RESTORED,
    NODE_SKIPPED,
    RUN_COMPLETED,
    RUN_FAILED,
    RUN_INTERRUPTED,
    RUN_RUNNING,
    RowCache,
    RunStore,
    fingerprints_for_workflow,
    item_key,
    node_fingerprint,
    schema_digest,
    stable_params,
    workflow_fingerprint,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _settings_from_config(monkeypatch):
    """These cases still patch Config; the store reads the editable row cap."""
    import services.runs.store.progress as progress_module

    monkeypatch.setattr(
        progress_module,
        'get_setting',
        lambda key: Config.RUN_MAX_ROWS_PER_NODE if key == 'run_max_rows_per_node' else None,
    )


@pytest.fixture
def store(tmp_path):
    s = RunStore(str(tmp_path / 'runs.db'))
    yield s
    s.close()


def _wf(nodes=None, conns=None):
    return {'nodes': nodes or [], 'connections': conns or []}


def _node(nid='node-1', ntype='source', operation='', params=None):
    return {'id': nid, 'type': ntype, 'operation': operation, 'params': params or {'keyword': '三亚'}}


def _start(store, run_id='r1', name='wf', fp='fp-a', total=0):
    store.start_run(run_id, name, fp, node_total=total)


class _DepthLock:
    """An RLock stand-in that records, per thread, whether it is currently held.

    Used to pin the deadlock invariant: a log line emitted while this lock is held can
    re-enter the console sink, which wants the same lock from another thread (AB-BA)."""

    def __init__(self):
        self._inner = threading.RLock()
        self._depth: dict[int, int] = {}

    def _held(self) -> int:
        return self._depth.get(threading.get_ident(), 0)

    def acquire(self, *args, **kwargs):
        got = self._inner.acquire(*args, **kwargs)
        if got:
            self._depth[threading.get_ident()] = self._held() + 1
        return got

    def release(self):
        self._depth[threading.get_ident()] -= 1
        self._inner.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


# ─── item identity ─────────────────────────────────────────────────────


class TestWatermarks:
    def test_round_trip_and_clear_all(self, store):
        assert store.get_watermark('wm:fp') is None
        store.save_watermark('wm:fp', 'bilibili', 'BV号', 'BV1', 'r1')
        found = store.get_watermark('wm:fp')
        assert found['last_key'] == 'BV1'
        assert found['field'] == 'BV号'
        assert found['run_id'] == 'r1'
        store.save_watermark('wm:fp', 'bilibili', 'BV号', 'BV2', 'r2')
        assert store.get_watermark('wm:fp')['last_key'] == 'BV2'
        store.clear_all()
        assert store.get_watermark('wm:fp') is None

    def test_an_empty_key_is_not_saved(self, store):
        store.save_watermark('wm:fp', 'bilibili', 'BV号', '', 'r1')
        assert store.get_watermark('wm:fp') is None


class TestItemKey:
    def test_url_field_wins_over_text(self):
        a = {'链接': 'https://x/1', '标题': 'T1', '正文': 'B'}
        b = {'链接': 'https://x/1', '标题': 'T2', '正文': '完全不同'}
        assert item_key(a) == item_key(b)

    def test_different_urls_differ(self):
        assert item_key({'链接': 'https://x/1'}) != item_key({'链接': 'https://x/2'})

    def test_all_url_column_variants_are_recognised(self):
        # Crawlers emit different link column names per platform; all must
        # identify equally, else a resumed crawl re-collects the same post.
        keys = {item_key({field: 'https://x/9'}) for field in ('链接', '笔记链接', '文章链接', '原文链接', 'url')}
        assert len(keys) == 1

    def test_text_fallback_ignores_body_tail(self):
        base = {'标题': 'T', '作者': 'A', '正文': '长' * 300}
        tail_changed = {'标题': 'T', '作者': 'A', '正文': '长' * 200 + '不同内容' * 100}
        assert item_key(base) == item_key(tail_changed)

    def test_text_fallback_responds_to_head_changes(self):
        base = {'标题': 'T', '作者': 'A', '正文': '开头相同'}
        other = {'标题': 'T', '作者': 'A', '正文': '开头不同'}
        assert item_key(base) != item_key(other)

    def test_non_dict_items_stay_distinct(self):
        assert item_key('a') != item_key('b')
        assert item_key('a') == item_key('a')

    def test_empty_dict_falls_back_to_json_identity(self):
        assert item_key({}) == item_key({})
        assert item_key({}) != item_key({'x': 1})

    def test_a_comment_is_the_same_comment_at_a_different_floor(self):
        """The resume invariant a comment table cannot get from the whole-row hash.

        A comment row deliberately keeps out of ``_URL_FIELDS`` / ``_AUTHOR_FIELDS`` /
        ``_BODY_FIELDS`` (``crawlers/commenting/session.py`` says why: every comment of one article
        would otherwise hash alike and all but the first would be dropped), so it used to
        fall through to a hash of the WHOLE row — and that row carries 楼层, which a fresh
        harness numbers from 1 again. 继续 over a re-walked article therefore re-stored every
        comment a second time with invented floors. ``评论ID`` is the only field that survives
        a replay, so it now answers for the row.
        """
        a = {'平台': 'hongguo', '文章URL': '', '剧名': '甲', '集序号': 1, '评论ID': '900', '楼层': 21, '评论内容': '好'}
        b = dict(a, 楼层=5, 父楼层=2, 集序号=3, 剧名='')
        assert item_key(a) == item_key(b), 'the same comment at another floor is not a new item'

    def test_two_comments_never_share_a_key(self):
        base = {'平台': 'hongguo', '评论ID': '900', '评论内容': '好', '楼层': 1}
        assert item_key(base) != item_key(dict(base, 评论ID='901'))

    def test_two_platforms_id_spaces_do_not_meet(self):
        """A comment id is unique inside a site, not across them: a mixed-input comment node
        must not read 知乎's ``900`` as 微博's already-collected ``900``."""
        assert item_key({'平台': 'zhihu', '评论ID': '900'}) != item_key({'平台': 'weibo', '评论ID': '900'})

    def test_an_article_row_is_still_keyed_by_its_link(self):
        """The comment branch may not swallow the source node's identity: a row with a 链接
        and no 评论ID is an article, and two articles of one author are not one item."""
        assert item_key({'链接': 'https://x/1', '标题': 'A'}) == item_key({'链接': 'https://x/1', '标题': 'B'})
        assert item_key({'链接': 'https://x/1'}) != item_key({'链接': 'https://x/2'})

    def test_a_signed_link_is_the_same_item_after_it_is_re_signed(self):
        """小红书 hands out a fresh ``xsec_token`` on every visit for the same note.

        Hashing the whole URL made the same post a NEW item on every pass, so the dedupe ledger
        answered "not seen" and 继续 re-stored a set that had already been paid for. The token is a
        query string, not an identity.
        """
        first = {'笔记链接': 'https://www.xiaohongshu.com/explore/abc?xsec_token=AAA&xsec_source=pc_search'}
        second = {'笔记链接': 'https://www.xiaohongshu.com/explore/abc?xsec_token=BBB&xsec_source=pc_feed'}
        assert item_key(first) == item_key(second)

    def test_a_query_that_does_identify_something_is_kept(self):
        """Only KNOWN volatile names are dropped: a page marker still distinguishes two rows."""
        assert item_key({'链接': 'https://x/1?p=2'}) != item_key({'链接': 'https://x/1?p=3'})

    def test_a_note_site_id_beats_its_link(self):
        """The crawler already emits a session-independent 笔记ID; the ledger now prefers it."""
        labelled = {'平台': 'xiaohongshu', '笔记ID': 'abc', '笔记链接': 'https://x/abc?xsec_token=AAA'}
        moved = {'平台': 'xiaohongshu', '笔记ID': 'abc', '笔记链接': 'https://x/abc?xsec_token=ZZZ&extra=1'}
        assert item_key(labelled) == item_key(moved)
        # …and the same id on another platform is a different item, exactly like a comment id.
        assert item_key({'平台': 'a', '笔记ID': 'abc'}) != item_key({'平台': 'b', '笔记ID': 'abc'})


# ─── fingerprints ──────────────────────────────────────────────────────


class TestFingerprints:
    def test_node_fingerprint_tracks_definition(self):
        n = _node()
        assert node_fingerprint(n) != node_fingerprint(_node(params={'keyword': '海口'}))
        assert node_fingerprint(n) != node_fingerprint(_node(ntype='process'))
        assert node_fingerprint(n) != node_fingerprint(_node(operation='clean'))

    def test_a_python_node_fingerprint_tracks_the_script_version(self, monkeypatch):
        """The script's content produces the rows; its version must key them."""
        from services import python_scripts

        versions = {'demo': 1}
        monkeypatch.setattr(python_scripts, 'find_script', lambda ref: {'id': ref, 'version': versions[ref]})
        node = _node(ntype='python', params={'script_id': 'demo'})
        first = node_fingerprint(node)
        versions['demo'] = 2
        assert node_fingerprint(node) != first, '继续 would adopt rows the edited script never produced'

    def test_node_fingerprint_ignores_volatile_params(self):
        # A tidied file name must not invalidate a stored crawl.
        plain = _node(params={'dataset_id': 'd1'})
        relabeled = _node(params={'dataset_id': 'd1', 'dataset_name': '新名字', 'row_count': 999})
        assert node_fingerprint(plain) == node_fingerprint(relabeled)
        # A 排布顺序 only reorders the canvas: it chooses no data, so it must not
        # re-key the name node's fingerprint (which feeds its children and the dedupe ledger).
        ordered = _node(params={'dataset_id': 'd1', 'layout_order': '3'})
        assert node_fingerprint(plain) == node_fingerprint(ordered)

    def test_where_a_run_gets_filed_is_not_a_new_computation(self):
        """The monitor's three boxes decide WHERE the capture goes, which capture to compare with
        and what to call it — not one row of the node's table. Keyed in, renaming a capture would
        invalidate a paid-for graph; that is the same mistake 排布顺序 used to make."""
        plain = _node(ntype='biblio', params={'entity_type': 'keyword'})
        watched = _node(
            ntype='biblio',
            params={
                'entity_type': 'keyword',
                'watch_project': '数字治理',
                'watch_baseline': '上月',
                'watch_label': '本周',
            },
        )
        assert node_fingerprint(plain) == node_fingerprint(watched)
        assert node_fingerprint(watched) != node_fingerprint(_node(ntype='biblio', params={'entity_type': 'author'})), (
            'a real setting still has to move the fingerprint'
        )

    def test_renaming_the_workflow_is_not_a_new_computation(self):
        """A 工作流命名 label describes the record, not the data.

        The label is a parameter, so it entered the name node's fingerprint — and a
        node's fingerprint feeds its children, so renaming one box invalidated the
        whole component. Worse, the crawl's dedupe ledger is scoped by
        ``'item:' + node_fingerprint``, so 继续 after a rename re-crawled and re-paid
        for every item it had already collected, over a canvas whose only edit was
        a word the crawler never reads.
        """

        def _labeled(label, keyword):
            return _wf(
                [
                    _node('node-1', 'name', params={'workflow_name': label}),
                    _node('node-2', params={'keyword': keyword}),
                ],
                [{'from': 'node-1', 'to': 'node-2'}],
            )

        before = fingerprints_for_workflow(_labeled('热门榜', '三亚'))
        after = fingerprints_for_workflow(_labeled('周排行榜', '三亚'))
        assert before == after, 'the whole chain moved because a label did'
        # The label still cannot hide a real change of what is crawled.
        moved = fingerprints_for_workflow(_labeled('周排行榜', '海口'))
        assert moved['node-2'] != after['node-2']

    def test_stable_params_drops_only_volatile_keys(self):
        kept = stable_params(
            {
                'dataset_id': 'd1',
                'dataset_name': 'n',
                'row_count': 5,
                'workflow_name': 'w',
                'recrawl': True,
            }
        )
        assert kept == {'dataset_id': 'd1'}

    def test_ticking_recrawl_does_not_move_the_dedupe_ledger(self):
        """重新采集 releases the scope's claims — so it must not first REPLACE that scope.

        While the checkbox was inside the fingerprint, ticking it produced a brand-new
        ``'item:' + fingerprint`` with nothing in it: the run collected again by accident,
        reported ``released 0``, and left the old claims stranded forever (a later crawl under
        the un-ticked fingerprint would skip items nobody can see). The same instruction is why
        a renamed workflow must not re-pay a crawl.
        """
        plain = _node(params={'keyword': '三亚', 'target_count': 3})
        ticking = _node(params={'keyword': '三亚', 'target_count': 3, 'recrawl': True})
        assert node_fingerprint(plain) == node_fingerprint(ticking)
        # And the data-choosing parameters still do move it.
        other = _node(params={'keyword': '海口', 'target_count': 3})
        assert node_fingerprint(plain) != node_fingerprint(other)

    def test_an_output_shape_switch_does_not_rekey_a_paid_crawl(self):
        """分片/格式/时间戳… describe how the file is spelled, not what is collected.

        A 700-row crawl interrupted, the user ticked “保留分片” and pressed 继续 — because the
        switch was inside the fingerprint, the node's durable rows were dropped and its cursor
        NULLed, so the walk re-opened every link and spent the account again for a table that
        already existed. The export is re-rendered from the kept ``node_rows`` anyway, so leaving
        these switches out strands no stale file — the next export honours the new shape.
        """
        base = {'keyword': '三亚', 'target_count': 3}
        plain = _node(params=dict(base))
        for switch in (
            {'keep_parts': True},
            {'part_size': 500},
            {'format': 'json'},
            {'per_article_file': True},
            {'live_export': True},
            {'part_timestamp': True},
            {'filename_timestamp': 'day'},
            {'filename_time_range': True},
            {'emit_latex': True},
            {'emit_latex_table': True},
        ):
            flipped = _node(params={**base, **switch})
            assert node_fingerprint(plain) == node_fingerprint(flipped), f'{switch} re-keyed the crawl'
        # A real data choice still moves it (this is not a blanket ignore).
        assert node_fingerprint(plain) != _node(params={**base, 'keyword': '海口'})

    def test_toggling_enabled_is_not_a_new_computation(self):
        """``enabled`` is an on/off instruction, not a choice of data — so, like the 重新采集
        switch, it must sit outside the node fingerprint: turning a still-present node off and
        back on cannot invalidate its stored rows or move the dedupe ledger."""
        on = _node(params={'keyword': '三亚', 'enabled': True})
        off = _node(params={'keyword': '三亚', 'enabled': False})
        absent = _node(params={'keyword': '三亚'})
        assert node_fingerprint(on) == node_fingerprint(off) == node_fingerprint(absent)

    def test_the_default_account_hashed_the_same_before_and_after_multi_account(self):
        """A BLANK 账号 IS the default account — the very session this node crawled as
        before multi-account existed. So absence and '' must hash alike, or the first
        save after the upgrade (whose panel stamps '' into every source node) would
        re-key every stored row and every resume cursor of every old canvas.

        A NAMED account still moves the fingerprint: it chooses a different session and
        a different device, and its cursor must not claim the default account's rows.
        """
        plain = _node(params={'keyword': '三亚'})
        blank = _node(params={'keyword': '三亚', 'account': ''})
        spaced = _node(params={'keyword': '三亚', 'account': '   '})
        assert node_fingerprint(plain) == node_fingerprint(blank) == node_fingerprint(spaced)
        named = _node(params={'keyword': '三亚', 'account': 'work'})
        assert node_fingerprint(named) != node_fingerprint(plain)
        # "default" is that same login spelled as a NAME — which is what the candidate list
        # and a new node's preselection hand out. Kept in the hash, one session owned two
        # fingerprints and 继续 could not find the rows it had already paid for.
        by_name = _node(params={'keyword': '三亚', 'account': 'default'})
        assert node_fingerprint(by_name) == node_fingerprint(plain) == node_fingerprint(blank)
        assert node_fingerprint(by_name) != node_fingerprint(named)

    def test_a_blank_model_hashed_the_same_as_no_model_at_all(self):
        """A BLANK 模型 IS 跟随全局 — the run's single global model, exactly what an
        LLM node used before per-node models existed. So absence and '' must hash
        alike, or merely reopening a node panel and picking “跟随全局” (which stamps
        '' into params) would re-key every paid LLM row and the children's dedupe
        scope of an old canvas.

        A NAMED model still moves the fingerprint: it chooses a different model, and
        per the design that makes it a different answer — its cached answers must not
        claim the global model's.
        """
        plain = _node(ntype='process', operation='emotion', params={'text_column': '正文', 'mode': 'llm'})
        blank = _node(ntype='process', operation='emotion', params={'text_column': '正文', 'mode': 'llm', 'model': ''})
        spaced = _node(
            ntype='process', operation='emotion', params={'text_column': '正文', 'mode': 'llm', 'model': '  '}
        )
        assert node_fingerprint(plain) == node_fingerprint(blank) == node_fingerprint(spaced)
        named = _node(
            ntype='process', operation='emotion', params={'text_column': '正文', 'mode': 'llm', 'model': 'qwen2.5:7b'}
        )
        assert node_fingerprint(named) != node_fingerprint(plain)

    def test_structure_fingerprint_treats_a_disabled_node_as_absent(self):
        """The resume key is computed on the EFFECTIVE graph, so a disabled node is the same as a
        deleted one — and re-enabling it returns to the original identity, keeping the interrupted
        run resumable."""
        from engine.workflow import effective_workflow

        base = _wf([_node('node-1'), _node('node-2', ntype='analysis')], [{'from': 'node-1', 'to': 'node-2'}])
        full_fp = workflow_fingerprint(effective_workflow(base))
        disabled = _wf(
            [_node('node-1'), _node('node-2', ntype='analysis', params={'enabled': False})],
            [{'from': 'node-1', 'to': 'node-2'}],
        )
        assert workflow_fingerprint(effective_workflow(disabled)) != full_fp
        # With node-2 gone from the graph, its identity is that of the single-node canvas.
        assert workflow_fingerprint(effective_workflow(disabled)) == workflow_fingerprint(_wf([_node('node-1')], []))
        reenabled = _wf(
            [_node('node-1'), _node('node-2', ntype='analysis', params={'enabled': True})],
            [{'from': 'node-1', 'to': 'node-2'}],
        )
        assert workflow_fingerprint(effective_workflow(reenabled)) == full_fp

    def test_parent_change_cascades_into_child_fingerprint(self):
        parent = _node('node-1')
        child = _node('node-2', ntype='analysis')
        same = node_fingerprint(child, upstream=(node_fingerprint(parent),))
        changed = node_fingerprint(child, upstream=(node_fingerprint(_node(params={'keyword': '别的'})),))
        assert same != changed

    def test_workflow_fingerprint_is_structure_only(self):
        nodes = [_node('node-1'), _node('node-2', ntype='analysis')]
        conns = [{'from': 'node-1', 'to': 'node-2'}]
        wf = _wf(nodes, conns)
        tweaked = _wf(
            [_node('node-1', params={'keyword': '海口'}), _node('node-2', ntype='analysis')],
            conns,
        )
        assert workflow_fingerprint(wf) == workflow_fingerprint(tweaked)
        # ...but adding a node *is* a structure change.
        assert workflow_fingerprint(wf) != workflow_fingerprint(_wf(nodes + [_node('node-3', ntype='output')], conns))

    def test_workflow_fingerprint_stable_across_restart(self, store, sample_rows):
        """The resume banner matches on this hash — a different value after a
        server restart would make every interrupted run unresumable."""
        nodes = [_node('node-1'), _node('node-2', ntype='analysis')]
        wf = _wf(nodes, [{'from': 'node-1', 'to': 'node-2'}])
        fp = workflow_fingerprint(wf)
        _start(store, fp=fp)
        store.append_rows('r1', 'node-1', sample_rows)
        expected = store.load_rows('r1', 'node-1')
        store._conn.close()

        reopened = RunStore(store.db_path)
        try:
            assert workflow_fingerprint(wf) == fp
            assert [r['run_id'] for r in reopened.list_resumable(fp)] == ['r1']
            assert reopened.load_rows('r1', 'node-1') == expected
            assert reopened.get_run('r1') is not None
        finally:
            reopened._conn.close()

    def test_fingerprints_for_workflow_walks_topologically(self):
        nodes = [_node('node-1'), _node('node-2', ntype='analysis'), _node('node-3', ntype='output')]
        conns = [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'node-3'}]
        fps = fingerprints_for_workflow(_wf(nodes, conns))
        assert set(fps) == {'node-1', 'node-2', 'node-3'}
        # Child identity must embed the parent: changing the source keyword...
        nodes2 = [_node('node-1', params={'keyword': '海口'}), nodes[1], nodes[2]]
        fps2 = fingerprints_for_workflow(_wf(nodes2, conns))
        assert fps['node-3'] != fps2['node-3']

    def test_fingerprints_for_workflow_survives_a_cycle(self):
        # The engine rejects cycles anyway; the fingerprint walk must not loop.
        nodes = [_node('node-1'), _node('node-2'), _node('node-3')]
        conns = [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'node-1'}]
        fps = fingerprints_for_workflow(_wf(nodes, conns))
        assert 'node-3' in fps  # acyclic tail still computed


# ─── startup recovery ───────────────────────────────────────────────────


class TestAFreshAttemptDoesNotInheritTheLastReason:
    """``begin_node`` is a fresh visit. The previous attempt's failure sentence and finish stamp
    belong to THAT attempt; leaving them made the badge report a wall this attempt never met."""

    def test_begin_node_clears_the_previous_error_and_finish_stamp(self, store):
        _start(store)
        store.begin_node('r1', 'node-1', 'source', fingerprint='fp')
        store.finish_node('r1', 'node-1', NODE_FAILED, error='cookie expired')
        failed = store.node_statuses('r1')['node-1']
        assert failed['error'] == 'cookie expired' and failed['finished_at']

        store.begin_node('r1', 'node-1', 'source', fingerprint='fp')
        fresh = store.node_statuses('r1')['node-1']
        assert fresh['status'] == 'running'
        assert fresh['error'] == '', 'the new attempt reported the previous attempt’s failure'
        assert fresh['finished_at'] is None


class TestPromoteStale:
    def test_reopening_promotes_running_to_interrupted(self, store, tmp_path):
        _start(store)
        store.begin_node('r1', 'node-1', 'source', fingerprint='fp')
        store._conn.close()
        promoted = RunStore(str(tmp_path / 'runs.db'))  # same file, fresh process
        try:
            assert promoted.get_run('r1')['status'] == RUN_INTERRUPTED
            # Nothing had been published when the process died, so this node kept
            # nothing. ``partial`` would promise rows that are not there — and this
            # is the same rule the live path applies (``run_node_durable`` settles on
            # the rows in hand), which the promotion used to contradict by marking
            # every interrupted node partial whatever it had produced.
            assert promoted.node_statuses('r1')['node-1']['status'] == NODE_FAILED
        finally:
            promoted._conn.close()

    def test_a_kill_that_left_rows_behind_reports_the_rows_it_kept(self, store, tmp_path, sample_rows):
        """The record's 已存行数 must survive the kill that skipped the write.

        ``node_runs.row_count`` is written by ``finish_node`` — precisely the call a
        killed process never reaches — so the column still held the 0 that
        ``begin_node`` wrote while the rows themselves were safe in ``node_rows``.
        Two things read that column: the run-records panel (``rows_kept``), and the
        续跑 node, which picks "the fullest node" to adopt by it. A crawl killed at
        row 4 therefore showed up as a run that had kept nothing, and the user —
        told there was nothing there — discarded paid-for data.
        """
        _start(store)
        store.begin_node('r1', 'node-1', 'source', fingerprint='fp')
        store.append_rows('r1', 'node-1', sample_rows)
        store.begin_node('r1', 'node-2', 'analysis', fingerprint='fp2')  # started, published nothing
        assert store.node_statuses('r1')['node-1']['row_count'] == 0, (
            'the stored count is what the kill leaves behind — this is the bug being fixed'
        )
        store._conn.close()

        promoted = RunStore(str(tmp_path / 'runs.db'))
        try:
            nodes = promoted.node_statuses('r1')
            assert nodes['node-1']['status'] == NODE_PARTIAL
            assert nodes['node-1']['row_count'] == 4, '4 of the 5 sample rows survive dedupe; the panel must say 4'
            assert nodes['node-2']['status'] == NODE_FAILED
            assert nodes['node-2']['row_count'] == 0
            resumable = {run['run_id']: run for run in promoted.list_resumable()}
            assert resumable['r1']['rows_kept'] == 4, 'the banner/record shows the rows the crawl really holds'
            # A set: which nodes are open is the contract, their row order is not.
            assert set(resumable['r1']['partial_nodes']) == {'node-1', 'node-2'}
            # The run's own finished-node count is recomputed too: a promoted run is
            # read by the same panel as any other.
            assert promoted.get_run('r1')['node_done'] == 0
        finally:
            promoted._conn.close()

    def test_promotion_touches_nothing_else(self, store):
        _start(store, 'r-done')
        store.finish_run('r-done', RUN_COMPLETED)
        _start(store, 'r-live')
        store.begin_node('r-live', 'n1', 'source')
        ids = store.promote_stale_runs()
        assert ids == ['r-live']
        assert store.get_run('r-done')['status'] == RUN_COMPLETED
        # A second pass is a no-op.
        assert store.promote_stale_runs() == []

    def test_promotion_never_reports_more_done_nodes_than_this_attempt_has(self, store):
        """A resumed-then-killed run used to settle at n/N with n > N.

        The first attempt finished three nodes; the canvas then lost two of them and 继续 re-set
        ``node_total`` to 1. The old ``done`` rows stay on the record (by design), so counting the
        whole record on restart read 3/1. The claim's own total is the ceiling.
        """
        _start(store, 'r1', total=3)
        for nid in ('n1', 'n2', 'n3'):
            store.begin_node('r1', nid, 'source')
            store.finish_node('r1', nid, NODE_DONE)
        # The 继续 that follows a smaller canvas: same run id, new total, progress starts at 0.
        _start(store, 'r1', total=1)
        promoted = store.promote_stale_runs()
        assert promoted == ['r1']
        run = store.get_run('r1')
        assert run['node_total'] == 1
        assert run['node_done'] == 1, 'the record claimed more completed nodes than the attempt had'


# ─── run / node lifecycle ───────────────────────────────────────────────


class TestLifecycle:
    def test_a_resumed_run_describes_the_attempt_that_resumed_it(self, store):
        """``mode``/``headless``/``workflow_name`` are facts about THIS attempt.

        A resumed run reuses the record by id, and the conflict update only carried
        the fields its first author remembered. So flipping 并行 or 窗口 and pressing
        继续 left the record's chips describing an older attempt — the very invariant
        the 串行/并行 tag exists to state — and renaming the workflow left it filed
        under the old name, which is worse than a wrong label: that name is the key
        every preview/chart/export probe looks rows up by, so the rows the run had
        kept stopped being findable.
        """
        store.start_run('r1', '热门榜', 'fp-a', mode='serial', headless=True)
        store.finish_run('r1', RUN_INTERRUPTED)
        store.start_run('r1', '热门榜 + 周排行榜', 'fp-b', mode='parallel', headless=False, lang='en', wf_count=2)
        run = store.get_run('r1')
        assert (run['mode'], run['headless'], run['wf_count']) == ('parallel', 0, 2)
        assert run['workflow_name'] == '热门榜 + 周排行榜'
        assert run['workflow_fingerprint'] == 'fp-b'
        assert run['lang'] == 'en'
        # The reset a resume needs, and the date the work began, which is not now.
        assert run['status'] == RUN_RUNNING and run['finished_at'] is None and run['note'] is None

    def test_a_resume_resets_node_done_so_the_progress_never_lies(self, store):
        """``node_done`` is written only at finish/settle, so a resume that refreshed ``node_total``
        but left ``node_done`` would render the PREVIOUS attempt's 3/N for a run that has produced
        nothing yet this time — the same "4/3" the finish path refuses. A re-described run must
        start its done-count at 0."""
        store.start_run('r1', 'wf', 'fp-a', node_total=5)
        for nid in ('n1', 'n2', 'n3'):
            store.begin_node('r1', nid, 'process', fingerprint='f-' + nid)
            store.finish_node('r1', nid, NODE_DONE)
        store.finish_run('r1', RUN_INTERRUPTED)
        assert store.get_run('r1')['node_done'] == 3, 'the interrupted attempt recorded its 3 done nodes'

        # Resume with a smaller graph (the user disabled 2 nodes): both counts must reflect THIS attempt.
        store.start_run('r1', 'wf', 'fp-b', node_total=3)
        run = store.get_run('r1')
        assert run['node_total'] == 3 and run['node_done'] == 0, 'a resumed run showed old progress'

        # A named workflow the user switched off for this attempt owns no row of its own, so the
        # record's only trace of it is ``skipped_workflows`` — what the panel names under 跳过.
        store.start_run('r-skip', '跑', 'fp-s', wf_count=1, skipped_workflows='不跑 + 也不跑')
        run = store.get_run('r-skip')
        assert run['skipped_workflows'] == '不跑 + 也不跑'
        listed = store.list_resumable('fp-s', include_finished=True)
        assert any(r['run_id'] == 'r-skip' and r['skipped_workflows'] == '不跑 + 也不跑' for r in listed)

    def test_skipped_workflows_defaults_empty_and_refreshes_on_resume(self, store):
        # No switches → empty string, not None; a resume refreshes it like the other description
        # fields (the same ON CONFLICT re-describe that fixes mode/headless/name).
        store.start_run('r-empty', 'A', 'fp-e')
        assert store.get_run('r-empty')['skipped_workflows'] == ''
        store.start_run('r-empty', 'A', 'fp-e', skipped_workflows='B')
        assert store.get_run('r-empty')['skipped_workflows'] == 'B'

    def test_finish_run_counts_only_nodes_that_really_finished(self, store):
        _start(store)
        store.begin_node('r1', 'a', 'source')
        store.finish_node('r1', 'a', NODE_DONE)
        store.begin_node('r1', 'b', 'analysis')
        store.finish_node('r1', 'b', NODE_SKIPPED)
        store.begin_node('r1', 'c', 'output')
        store.finish_node('r1', 'c', NODE_PARTIAL)
        store.begin_node('r1', 'd', 'output')
        store.finish_node('r1', 'd', NODE_FAILED)
        store.begin_node('r1', 'e', 'visualize')
        store.finish_node('r1', 'e', NODE_RESTORED)
        store.finish_run('r1', RUN_FAILED)
        run = store.get_run('r1')
        # Neither a starved node, nor one that died, nor one that only half
        # delivered is "done" — and the console already refuses to count them
        # (``completed_nodes``), so the record and the console now print one answer
        # instead of “1/4” and “4/4 个节点完成” for the same run. A restored node
        # does count: its rows are in hand, which is the only test that matters.
        assert run['node_done'] == 2
        assert run['status'] == RUN_FAILED

    def test_a_node_that_is_still_running_is_not_counted_as_done(self, store):
        """`running` is neither done nor failed, and the count used to be a BLACKLIST.

        Excluding only pending/skipped/failed/partial left ``begin_node`` rows in the total, so
        ``runs.node_done`` could read higher than ``execution_state['completed_nodes']`` — the two
        numbers AGENTS requires to be one definition of "completed".
        """
        _start(store)
        store.begin_node('r1', 'a', 'source')
        store.finish_node('r1', 'a', NODE_DONE)
        store.begin_node('r1', 'b', 'analysis')  # still running when the verdict is written
        store.finish_run('r1', RUN_COMPLETED)
        assert store.get_run('r1')['node_done'] == 1

    def test_finish_run_scoped_to_attempted_drops_a_deleted_node(self, store):
        """A ``继续`` after a finished node was removed from the canvas must not report
        that ghost as done: its ``node_runs`` row survives (the record keeps deleted
        nodes) but it was never attempted this pass, so an ``n/N`` over all rows reads
        past ``node_total`` — the panel's "4/3". Scoping to the visited set fixes it."""
        _start(store)
        store.begin_node('r1', 'keep', 'source')
        store.finish_node('r1', 'keep', NODE_DONE)
        store.begin_node('r1', 'gone', 'analysis')
        store.finish_node('r1', 'gone', NODE_DONE)  # done in an earlier attempt
        # Unscoped whole-record count sees both; scoped to this attempt sees one.
        store.finish_run('r1', RUN_COMPLETED)
        assert store.get_run('r1')['node_done'] == 2
        store.finish_run('r1', RUN_COMPLETED, attempted={'keep'})
        assert store.get_run('r1')['node_done'] == 1

    def test_begin_node_stale_clears_the_cursor(self, store):
        """The cursor is the position of the rows that survived. When a node's
        definition changes its rows are dropped, so the old offset describes a
        different crawl and must go too — else a re-keyed source resumes at the
        previous keyword's page over an empty seed and under-collects."""
        _start(store)
        store.begin_node('r1', 'n1', 'source', fingerprint='fp-a')
        store.finish_node('r1', 'n1', NODE_DONE, cursor={'page': 8})
        assert store.get_cursor('r1', 'n1') == {'page': 8}
        # Same definition: the position is still meaningful, keep it.
        assert store.begin_node('r1', 'n1', 'source', fingerprint='fp-a') is False
        assert store.get_cursor('r1', 'n1') == {'page': 8}
        # Re-keyed: rows are gone, so the cursor must be cleared for a clean restart.
        assert store.begin_node('r1', 'n1', 'source', fingerprint='fp-b') is True
        assert store.get_cursor('r1', 'n1') is None

    def test_begin_node_same_fingerprint_keeps_rows(self, store, sample_rows):
        _start(store)
        store.begin_node('r1', 'n1', 'source', fingerprint='fp')
        store.append_rows('r1', 'n1', sample_rows)
        store.finish_node('r1', 'n1', NODE_DONE)
        assert store.begin_node('r1', 'n1', 'source', fingerprint='fp') is False
        assert store.row_count('r1', 'n1') == 4  # dedup keeps 4 of 5 (shared URL)
        assert store.load_rows('r1', 'n1')

    def test_begin_node_changed_fingerprint_invalidates(self, store, sample_rows):
        _start(store)
        store.begin_node('r1', 'n1', 'source', fingerprint='fp-a')
        store.append_rows('r1', 'n1', sample_rows)
        store.finish_node('r1', 'n1', NODE_DONE)
        assert store.begin_node('r1', 'n1', 'source', fingerprint='fp-b') is True
        assert store.row_count('r1', 'n1') == 0
        assert store.load_rows('r1', 'n1') == []

    def test_cursor_roundtrip_and_corruption(self, store):
        _start(store)
        store.begin_node('r1', 'n1', 'source')
        assert store.get_cursor('r1', 'n1') is None
        store.save_cursor('r1', 'n1', {'page': 3, 'last': 'x'})
        assert store.get_cursor('r1', 'n1') == {'page': 3, 'last': 'x'}
        store._execute("UPDATE node_runs SET cursor_json = '{broken' WHERE run_id = 'r1' AND node_id = 'n1'")
        assert store.get_cursor('r1', 'n1') is None

    def test_settle_nodes_partial_or_failed_by_rows(self, store, sample_rows):
        _start(store)
        store.begin_node('r1', 'has-rows', 'source')
        store.append_rows('r1', 'has-rows', sample_rows)
        store.begin_node('r1', 'empty', 'analysis')
        assert store.settle_nodes('r1') == 2
        statuses = store.node_statuses('r1')
        assert statuses['has-rows']['status'] == NODE_PARTIAL
        assert statuses['empty']['status'] == NODE_FAILED

    def test_finish_node_stores_cursor_and_truncates_error(self, store):
        _start(store)
        store.begin_node('r1', 'n1', 'source')
        store.finish_node('r1', 'n1', NODE_FAILED, cursor={'page': 2}, error='x' * 5000)
        node = store.node_statuses('r1')['n1']
        assert node['cursor'] == {'page': 2}
        assert len(node['error']) <= 2000


# ─── rows: dedupe, caps, ordering ───────────────────────────────────────


class TestRows:
    def test_a_result_that_cannot_be_written_keeps_the_rows_it_replaced(self, store):
        """``replace_rows`` is ONE transaction, and an aborted one is wound back.

        The DELETE and the INSERT used to be two commits with the payload built in between, so a
        process killed in that gap — or an insert that refused (a full disk, a row that would not
        serialise) — left the node with no rows and no ``finish_node``. ``settle_nodes`` then read
        zero, and the record said a table that had been produced had produced nothing: the paid-for
        crawl was reported as an empty node. A rollback belongs here even though no other write in
        this store needs one: an open transaction would be committed by the NEXT write on the same
        connection, far from its cause."""
        import sqlite3

        class _RefusingInsert:
            def __init__(self, inner):
                self.inner = inner

            def execute(self, sql, params=()):
                return self.inner.execute(sql, params)

            def executemany(self, _sql, _payload):
                raise sqlite3.OperationalError('disk I/O error')

            def commit(self):
                self.inner.commit()

            def rollback(self):
                self.inner.rollback()

        store.replace_rows('r1', 'n1', [{'标题': 'a'}, {'标题': 'b'}])
        inner = store._conn
        store._conn = _RefusingInsert(inner)
        try:
            with pytest.raises(sqlite3.OperationalError):
                store.replace_rows('r1', 'n1', [{'标题': 'c'}])
        finally:
            store._conn = inner
        assert [row['标题'] for row in store.load_rows('r1', 'n1')] == ['a', 'b'], 'the delete survived its insert'

        # The next successful write replaces the node — and commits nothing of the aborted one.
        store.replace_rows('r1', 'n1', [{'标题': 'd'}])
        assert [row['标题'] for row in store.load_rows('r1', 'n1')] == ['d']

    def test_append_dedupes_within_batch(self, store, sample_rows):
        _start(store)
        kept, dropped = store.append_rows('r1', 'n1', sample_rows)
        assert (kept, dropped) == (4, 1)  # rows 0/3 share a URL

    def test_append_dedupes_across_batches_when_scoped(self, store, sample_rows):
        _start(store)
        store.append_rows('r1', 'n1', sample_rows[:2], dedupe_scope='sig')
        kept, dropped = store.append_rows('r1', 'n1', sample_rows[:2], dedupe_scope='sig')
        assert (kept, dropped) == (0, 2)
        # No scope ⇒ the store keeps whatever the caller sends.
        kept2, _ = store.append_rows('r1', 'n1', sample_rows[:2])
        assert kept2 == 2

    def test_row_cap_truncates_and_is_visible_in_row_count(self, store, sample_rows, monkeypatch):
        monkeypatch.setattr(Config, 'RUN_MAX_ROWS_PER_NODE', 3)
        _start(store)
        kept, _ = store.append_rows('r1', 'n1', sample_rows)
        assert kept == 3
        assert store.row_count('r1', 'n1') == 3

    def test_the_cap_is_counted_across_appends_not_only_within_one(self, store, sample_rows, monkeypatch):
        """The row budget is a property of the node, not of the call.

        A streaming sink appends one row at a time, so a cap that only looked
        inside the current batch would let a 5,000-row crawl through with the
        limit set to 3.
        """
        monkeypatch.setattr(Config, 'RUN_MAX_ROWS_PER_NODE', 3)
        _start(store)
        assert store.append_rows('r1', 'n1', sample_rows[:2])[0] == 2
        kept, _dropped = store.append_rows('r1', 'n1', sample_rows[2:5])
        assert kept == 1, 'only the slot the cap leaves was taken'
        assert store.row_count('r1', 'n1') == 3

    def test_the_row_cap_warning_is_emitted_while_the_store_lock_is_free(self, store, sample_rows, monkeypatch):
        # Deadlock guard: append_rows used to logger.warning INSIDE the SQLite RLock. That log
        # runs through the console handler into _push_log, which takes _completed_lock and then
        # the durable sink re-enters append_log → the same RLock; a concurrent add_log holds
        # _completed_lock and wants that RLock — AB-BA. The warning must fire OUTSIDE the lock.
        import logging

        from services.runs.store import progress as run_store_mod

        recorder = _DepthLock()
        store._lock = recorder
        monkeypatch.setattr(Config, 'RUN_MAX_ROWS_PER_NODE', 2)
        _start(store)

        held_at_emit = []

        class _Probe(logging.Handler):
            def emit(self, record):
                held_at_emit.append(recorder._held())

        probe = _Probe()
        run_store_mod.logger.addHandler(probe)
        try:
            store.append_rows('r1', 'n1', sample_rows)  # 5 rows over a cap of 2 → the cap fires
        finally:
            run_store_mod.logger.removeHandler(probe)
        assert held_at_emit, 'the cap warning never fired at all'
        assert max(held_at_emit) == 0, f'logged while _lock was held (depth={max(held_at_emit)}) → AB-BA'

    def test_a_capped_append_is_not_reported_as_a_ledger_dedupe(self, store, sample_rows, monkeypatch):
        # row_sink tells cap from 已采集 by the dropped count: a cap leaves dropped=0 (the row was
        # never tried against the ledger), a real already-collected skip sets dropped>0. Tallied
        # wrong, the console says “此前已采集” and advises “重新采集” — which releases claims the
        # disk cap never made and re-crawls into the same cap.
        monkeypatch.setattr(Config, 'RUN_MAX_ROWS_PER_NODE', 1)
        _start(store)
        assert store.append_rows('r1', 'n1', sample_rows[:1]) == (1, 0)
        assert store.append_rows('r1', 'n1', sample_rows[1:2]) == (0, 0), 'over-cap is not a dedupe'

    def test_a_real_dedupe_still_reports_dropped(self, store, sample_rows, monkeypatch):
        monkeypatch.setattr(Config, 'RUN_MAX_ROWS_PER_NODE', 100)
        _start(store)
        store.append_rows('r1', 'n1', sample_rows[:2], dedupe_scope='sig')
        assert store.append_rows('r1', 'n1', sample_rows[:2], dedupe_scope='sig') == (0, 2)

    def test_appending_never_counts_the_table_to_find_the_next_slot(self, store, monkeypatch):
        """The next-slot lookup is an index seek, not a scan.

        ``COUNT(*)`` per appended row made a long crawl quadratic in the size of
        its own table — 5,000 rows cost about 12.5 million row visits just to find
        where to write, on a sink the crawler calls once per scraped item. A
        statement log is the only honest way to pin that without timing the suite.
        """
        statements = []

        class Recorder:
            """Delegates to the real connection, remembering every statement.

            ``sqlite3.Connection`` refuses attribute assignment, so the seam has to
            be the object the store holds rather than a method on it.
            """

            def __init__(self, inner):
                self.inner = inner

            def execute(self, sql, params=()):
                statements.append(' '.join(sql.split()))
                return self.inner.execute(sql, params)

            def __getattr__(self, name):
                return getattr(self.inner, name)

        _start(store)
        monkeypatch.setattr(store, '_conn', Recorder(store._conn))
        for index in range(6):
            store.append_rows('r1', 'n1', [{'标题': f'row{index}', '链接': f'https://x.test/{index}'}])
        monkeypatch.undo()

        counted = [line for line in statements if 'COUNT(*) FROM node_rows' in line]
        assert not counted, f'the row sink counted the table once per append: {len(counted)} times'
        rows = store.load_rows('r1', 'n1')
        assert len(rows) == 6, 'and every row still has to land'
        stored = store._query('SELECT seq FROM node_rows WHERE run_id = ? AND node_id = ? ORDER BY seq', ('r1', 'n1'))
        seqs = [row[0] for row in stored]
        assert seqs == list(range(6)), f'slots must stay dense for the cap to mean anything: {seqs}'

    def test_the_cap_warning_names_the_node_as_the_user_named_it(self, store, sample_rows, monkeypatch, caplog):
        """The store only holds the id, so the caller hands down the label — and
        a console saying ``node-7`` is no use to whoever renamed that box."""
        monkeypatch.setattr(Config, 'RUN_MAX_ROWS_PER_NODE', 2)
        _start(store)
        with caplog.at_level('WARNING'):
            store.append_rows('r1', 'n1', sample_rows, label='周报 #n1')
        assert '周报 #n1' in caplog.text
        caplog.clear()
        with caplog.at_level('WARNING'):
            store.replace_rows('r1', 'n2', sample_rows)
        assert 'n2' in caplog.text, 'without a label the id still has to appear'

    def test_replace_rows_swaps_content_and_keeps_order(self, store, sample_rows):
        _start(store)
        store.append_rows('r1', 'n1', sample_rows)
        replaced = list(reversed(sample_rows[:2]))
        assert store.replace_rows('r1', 'n1', replaced) == 2
        assert store.load_rows('r1', 'n1') == replaced

    def test_replace_rows_respects_cap(self, store, sample_rows, monkeypatch):
        monkeypatch.setattr(Config, 'RUN_MAX_ROWS_PER_NODE', 2)
        _start(store)
        store.replace_rows('r1', 'n1', sample_rows)
        assert store.row_count('r1', 'n1') == 2

    def test_load_rows_skips_unparseable_payloads(self, store, sample_rows):
        _start(store)
        store.append_rows('r1', 'n1', sample_rows[:1])
        store._execute(
            'INSERT INTO node_rows (run_id, node_id, seq, row_key, payload, created_at) '
            "VALUES ('r1','n1',99,'k','{nope','x')"
        )
        rows = store.load_rows('r1', 'n1')
        assert len(rows) == 1

    def test_nan_and_inf_round_trip_as_null(self, store):
        _start(store)
        store.append_rows('r1', 'n1', [{'标题': 't', 'v': float('nan'), 'w': float('inf')}])
        row = store.load_rows('r1', 'n1')[0]
        assert row['v'] is None and row['w'] is None

    def test_latest_rows_prefers_newest_run_pinned_by_fingerprint(self, store, sample_rows):
        _start(store, 'rA', fp='fp-a')
        store.append_rows('rA', 'node-1', sample_rows[:1])
        _start(store, 'rB', fp='fp-b')
        store.append_rows('rB', 'node-1', sample_rows[:2])
        assert store.latest_rows('node-1')[0] == 'rB'
        run_id, rows = store.latest_rows('node-1', fingerprint='fp-a')
        assert (run_id, len(rows)) == ('rA', 1)
        assert store.latest_rows('node-missing') == ('', [])

    def test_row_count_and_pending_status_helpers(self, store):
        _start(store)
        assert store.row_count('r1', 'n-none') == 0
        assert store.node_statuses('r1') == {}


# ─── dedupe ledger & caches ─────────────────────────────────────────────


class TestCaches:
    def test_claim_item_is_first_wins(self, store):
        assert store.claim_item('sig', 'k1', 'r1') is True
        assert store.claim_item('sig', 'k1', 'r2') is False
        assert store.claim_item('other', 'k1', 'r2') is True  # scope-isolated

    def test_forget_items_empties_scope_only(self, store):
        store.claim_item('s1', 'a')
        store.claim_item('s2', 'b')
        assert store.forget_items('s1') == 1
        assert store.claim_item('s2', 'b') is False
        assert store.claim_item('s1', 'a') is True

    def test_delete_run_keeps_item_claims(self, store, sample_rows):
        _start(store)
        store.append_rows('r1', 'n1', sample_rows, dedupe_scope='sig')
        store.delete_run('r1')
        assert store.load_rows('r1', 'n1') == []
        # The crawl already paid for those items; a new run must still skip them.
        kept, dropped = store.append_rows('r1', 'n1', sample_rows, dedupe_scope='sig')
        assert (kept, dropped) == (0, 5)

    def test_forget_run_items_releases_only_that_runs_claims(self, store, sample_rows):
        _start(store)
        store.append_rows('r1', 'n1', sample_rows[:2], dedupe_scope='sig')
        _start(store, 'r2')
        store.append_rows('r2', 'n1', sample_rows[2:3], dedupe_scope='sig')
        assert store.forget_run_items('r1') == 2
        assert store.claim_item('sig', item_key(sample_rows[0]), 'rX') is True
        assert store.claim_item('sig', item_key(sample_rows[2]), 'rX') is False

    def test_llm_cache_put_get_and_prefixed_clear(self, store):
        store.cache_put('emotion|qwen|正文|abc', 'k', ['pos', 0.9])
        assert store.cache_get('emotion|qwen|正文|abc', 'k') == ['pos', 0.9]
        assert store.cache_get('missing', 'k') is None
        store.cache_put('tendency|qwen', 'k2', ['neg'])
        assert store.cache_clear('emotion') == 1
        assert store.cache_get('tendency|qwen', 'k2') == ['neg']
        assert store.cache_clear() == 1

    def test_row_cache_adapter(self, store):
        cache = RowCache(store, 'emotion|qwen3.5:9b|正文')
        assert cache.get(0, 'h1') is None
        cache.add(0, 'h1', ('pos', 0.8))
        assert cache.get(9, 'h1') == {'r': ['pos', 0.8]}  # index-free by design
        cache.discard()  # must remain a no-op: answers stay valuable

    def test_purge_skips_cache_entries_inside_window(self, store):
        store.cache_put('s', 'k', ['fresh'])
        assert store.purge()['cache_entries'] == 0
        assert store.cache_get('s', 'k') == ['fresh']


# ─── purge / stats ──────────────────────────────────────────────────────


class TestPurgeAndStats:
    def _aged_run(self, store, run_id, name, status, started_at=None):
        _start(store, run_id, name=name)
        if started_at:
            store._execute('UPDATE runs SET started_at = ? WHERE run_id = ?', (started_at, run_id))
        if status != RUN_RUNNING:
            store.finish_run(run_id, status)

    def test_age_cutoff_removes_everything_older(self, store):
        self._aged_run(store, 'ancient', 'wf', RUN_COMPLETED, started_at='2020-01-01T00:00:00')
        self._aged_run(store, 'fresh', 'wf', RUN_INTERRUPTED)
        removed = store.purge(keep_per_workflow=50, keep_days=30)['runs']
        assert removed == 1
        assert store.get_run('ancient') is None
        assert store.get_run('fresh') is not None

    def test_age_never_deletes_a_run_that_still_owes_a_verdict(self, store):
        """An interrupted record IS the cursor a 继续 needs; retention used to delete one from
        a 31-day-old restart with nothing said, making the resume banner's promise a lie."""
        self._aged_run(store, 'oldstop', 'wf', RUN_INTERRUPTED, started_at='2020-01-01T00:00:00')
        assert store.purge(keep_per_workflow=50, keep_days=30)['runs'] == 0
        assert store.get_run('oldstop') is not None

    def test_per_workflow_cap_favours_interrupted_runs(self, store):
        # 3 completed + 1 interrupted under one name, keep=1: the interrupted
        # one survives because somebody may still continue it.
        for i, status in enumerate([RUN_COMPLETED, RUN_INTERRUPTED, RUN_COMPLETED, RUN_COMPLETED]):
            _start(store, f'r{i}', name='wf')
            if status != RUN_RUNNING:
                store.finish_run(f'r{i}', status)
        removed = store.purge(keep_per_workflow=1, keep_days=3650)['runs']
        assert removed == 3
        alive = [r['run_id'] for r in store.list_resumable(include_finished=True)]
        assert alive == ['r1']

    def test_purge_protects_every_id_in_a_list(self, store):
        """A serial run closes one record per workflow, and the sweep that follows names
        all of them.

        An exclusion that arrives stringified matches no row — ``str(['r1'])`` is the
        literal ``"['r1']"`` — and the sweep meant to protect the fresh records then
        deletes them, taking rows the user paid for minutes earlier. That is a real
        regression this repo has already met once in another layer: the protection has to
        survive the hand-over, not just exist at both ends.
        """
        for rid in ('r1', 'r2', 'r3'):
            _start(store, rid, name='wf')
            store.finish_run(rid, RUN_COMPLETED)
        assert store.purge(keep_per_workflow=0, keep_days=3650, exclude_run_id=['r1', 'r2'])['runs'] == 1
        assert store.get_run('r1') is not None and store.get_run('r2') is not None
        assert store.get_run('r3') is None

    def test_purge_removes_rows_of_doomed_runs(self, store, sample_rows):
        self._aged_run(store, 'old', 'wf', RUN_COMPLETED, started_at='2019-05-05T00:00:00')
        store.begin_node('old', 'n1', 'source')
        store.append_rows('old', 'n1', sample_rows)
        store.purge(keep_per_workflow=50, keep_days=30)
        assert store.row_count('old', 'n1') == 0

    def test_purge_releases_the_watermark_of_the_run_it_destroyed(self, store):
        """A watermark promises "everything up to here is already collected".

        Retention removes the rows AND the claim that pointed at them (``item_seen``); the other
        promise — ``source_watermarks.run_id`` — was left behind, so the next watermark crawl
        started after a boundary whose data no longer existed and returned fewer rows than asked,
        with nothing in the table showing the gap.
        """
        self._aged_run(store, 'old', 'wf', RUN_COMPLETED, started_at='2019-05-05T00:00:00')
        store.save_watermark('wm:fp', 'bilibili', 'BV号', 'BV9', 'old')
        assert store.get_watermark('wm:fp') is not None
        store.purge(keep_per_workflow=50, keep_days=30)
        assert store.get_watermark('wm:fp') is None

    def test_a_spared_run_keeps_its_watermark(self, store):
        """Only the runs the sweep actually deleted release the promise they wrote."""
        self._aged_run(store, 'kept', 'wf', RUN_COMPLETED, started_at='2026-01-01T00:00:00')
        store.save_watermark('wm:fp', 'bilibili', 'BV号', 'BV9', 'kept')
        store.purge(keep_per_workflow=50, keep_days=3650)
        assert store.get_watermark('wm:fp') is not None

    def test_purge_releases_the_claims_of_the_rows_it_destroyed(self, store, sample_rows):
        """Retention deletes rows, so "already collected" has to go with them.

        ``item_seen`` is what lets a crawl skip what it already has, and its entry
        outlived the data when the run that made it was aged out or trimmed by the
        per-workflow cap: the next crawl of the same signature quietly returned fewer
        rows than the user asked for — a gap with no visible shape, and no way back
        except “重新采集”. A *manual* run deletion still keeps its claims (see
        ``test_delete_run_keeps_item_claims``): there the user removed a record while
        knowing the crawl was already paid for; here the storage decided for them.
        """
        self._aged_run(store, 'old', 'wf', RUN_COMPLETED, started_at='2019-05-05T00:00:00')
        store.begin_node('old', 'n1', 'source', fingerprint='fp')
        store.append_rows('old', 'n1', sample_rows[:2], dedupe_scope='item:fp')
        first = item_key(sample_rows[0])
        assert store.claim_item('item:fp', first, 'other') is False, 'the crawl above already claimed this item'
        store.purge(keep_per_workflow=50, keep_days=30)
        assert store.row_count('old', 'n1') == 0
        assert store.claim_item('item:fp', first, 'other') is True, (
            'an item whose rows were purged is still claimed, so no later crawl will ever collect it again'
        )

    def test_purge_keeps_the_claims_of_a_spared_pinned_run(self, store, sample_rows):
        """A pin that spares the record must spare its "已采集" ledger too. Deleting the claims
        by age alone made the next crawl re-fetch every post the kept table already held."""
        self._aged_run(store, 'kept', 'wf', RUN_COMPLETED, started_at='2019-05-05T00:00:00')
        store.begin_node('kept', 'n1', 'source', fingerprint='fp')
        store.append_rows('kept', 'n1', sample_rows[:2], dedupe_scope='item:fp')
        first = item_key(sample_rows[0])
        store.purge(keep_per_workflow=50, keep_days=30, exclude_run_id='kept')
        assert store.row_count('kept', 'n1') == 2, 'the pin did not spare the record'
        assert store.claim_item('item:fp', first, 'other') is False, (
            'a spared run lost the ledger its kept rows promise'
        )

    def test_stats_counts_everything_it_tracks(self, store, sample_rows):
        _start(store)
        store.begin_node('r1', 'n1', 'source')
        store.append_rows('r1', 'n1', sample_rows)
        store.finish_run('r1', RUN_COMPLETED)
        store.cache_put('s', 'k', ['v'])
        stats = store.stats()
        assert stats['runs'] == 1
        assert stats['interrupted'] == 0
        assert stats['node_rows'] == 4
        assert stats['cache_entries'] == 1
        assert stats['bytes'] > 0

    def test_list_resumable_orders_newest_first_by_seq(self, store):
        for i in range(3):
            _start(store, f'r{i}', name='wf')
            store.finish_run(f'r{i}', RUN_INTERRUPTED)
        # Interrupted runs also keep running status in RESUMABLE — completed excluded:
        _start(store, 'done', name='wf')
        store.finish_run('done', RUN_COMPLETED)
        ids = [r['run_id'] for r in store.list_resumable()]
        assert ids == ['r2', 'r1', 'r0']
        assert all(r['resumable'] for r in store.list_resumable())


# ─── run → produced-files ledger ─────────────────────────────────────────


class TestRunFilesLedger:
    def test_records_and_lists_a_run_files(self, store):
        _start(store, 'r1', '热门榜')
        store.record_file('r1', 'node-2', '热门榜-src-node-2.part001.csv', 'part')
        store.record_file('r1', 'node-2', '热门榜-src-node-2.part002.csv', 'part')
        store.record_file('r1', 'node-2', '热门榜-src-node-2.csv', 'merged')
        store.record_file('r1', '', 'report-热门榜.html', 'report')
        assert {f['name'] for f in store.files_for_run('r1')} == {
            '热门榜-src-node-2.part001.csv',
            '热门榜-src-node-2.part002.csv',
            '热门榜-src-node-2.csv',
            'report-热门榜.html',
        }
        # The 分片 clear scopes to exactly (run, node, kind='part').
        parts = store.files_for_run('r1', node_id='node-2', kind='part')
        assert len(parts) == 2
        led = store.run_ledger()
        assert [e['run_id'] for e in led] == ['r1']
        assert led[0]['workflow_name'] == '热门榜'
        assert 'node-2' in led[0]['node_ids']

    def test_only_the_basename_is_stored(self, store):
        # A path handed in is reduced to its name: the browser resolves a file by *name* inside
        # EXPORT_DIR, so a stored path would be both a traversal surface and a lie once the folder
        # moves. This is the whole reason the ledger is not a list of absolute paths.
        _start(store, 'r2', 'wf', 'fp-b')
        store.record_file('r2', 'node-1', '/var/data/exports/a.csv', 'export')
        assert store.files_for_run('r2') == [
            {
                'name': 'a.csv',
                'kind': 'export',
                'node_id': 'node-1',
                'group_name': '',
                'group': '',
                'run_id': 'r2',
            }
        ]

    def test_re_recording_the_same_name_does_not_duplicate(self, store):
        _start(store, 'r3', 'wf', 'fp-c')
        store.record_file('r3', 'node-1', 'snap.live.csv', 'live')
        store.record_file('r3', 'node-1', 'snap.live.csv', 'live')
        assert len(store.files_for_run('r3')) == 1

    def test_blank_run_or_name_records_nothing(self, store):
        assert store.record_file('', 'n', 'x.csv', 'part') is False
        assert store.record_file('r1', 'n', '', 'part') is False

    def test_forget_file_drops_only_the_group_that_was_deleted(self, store):
        # Two runs may write the same basename into different group folders. They are different
        # files, so deleting one run's copy must leave the other run's ledger row (and its tree)
        # intact; the old name-only delete made both vanish.
        _start(store, 'rA', 'a', 'fpA')
        _start(store, 'rB', 'b', 'fpB')
        store.record_file('rA', 'node-1', 'shared.csv', 'export', group='gA')
        store.record_file('rB', 'node-1', 'shared.csv', 'export', group='gB')
        assert store.forget_file('shared.csv', group='gA') == 1
        assert store.files_for_run('rA') == []
        assert [row['name'] for row in store.files_for_run('rB')] == ['shared.csv']
        # ``run_id`` narrows even further (the API knows it for clear-run).
        assert store.forget_file('shared.csv', run_id='rB') == 1
        assert store.files_for_run('rB') == []

    def test_a_resumed_run_keeps_its_export_group(self, store, tmp_path):
        store.start_run('r-g', 'wf', 'fp-g', export_dir=str(tmp_path))
        group = store.get_run('r-g')['export_group']
        assert group
        # A 继续 rewrites the record's description; the folder it has already filed into stays.
        store.start_run('r-g', 'wf renamed', 'fp-g', export_dir=str(tmp_path))
        assert store.get_run('r-g')['export_group'] == group

    def test_delete_run_and_purge_drop_the_ledger(self, store):
        _start(store, 'r1', 'wf', 'fp')
        store.record_file('r1', 'node-1', 'x.csv', 'export')
        store.delete_run('r1')
        assert store.files_for_run('r1') == []
        # purge: the record ages out, so its file map goes with it (the files themselves stay).
        _start(store, 'r2', 'wf', 'fp')
        store.record_file('r2', 'node-1', 'y.csv', 'export')
        store.purge(keep_per_workflow=0, keep_days=3650)
        assert store.files_for_run('r2') == []


# ─── concurrency ────────────────────────────────────────────────────────


class TestConcurrency:
    def test_closing_waits_for_a_query_that_holds_the_store(self, store):
        """The hazard: finalising the SQLite handle while another thread is inside ``execute``
        on it does not raise, it faults the process (measured as a mid-suite
        ``Windows fatal exception: access violation`` from a housekeeping sweep racing the
        ``client`` fixture's teardown). The lock is what serialises the two, so a close that
        respects it has to WAIT — and that is checkable without killing the run."""
        _start(store)
        store.row_count('r1', 'n1')  # warm the connection before anybody is allowed to hold it
        held = threading.Event()
        released = threading.Event()
        closed = threading.Event()

        def reader():
            with store._lock:
                held.set()
                released.wait(2.0)
                store.row_count('r1', 'n1')

        def closer():
            store.close()
            closed.set()

        reader_thread = threading.Thread(target=reader)
        reader_thread.start()
        assert held.wait(2.0), 'the reader never took the lock'
        closer_thread = threading.Thread(target=closer)
        closer_thread.start()
        closer_thread.join(0.2)
        assert closer_thread.is_alive(), 'close() went through without the store lock'
        released.set()
        closer_thread.join(2.0)
        reader_thread.join(2.0)
        assert closed.is_set(), 'the close never finished once the lock was free'

    def test_close_is_idempotent(self, store):
        """A teardown that runs twice must not turn into an error the caller cannot see past."""
        store.close()
        store.close()
        assert store._conn is None

    def test_parallel_appends_under_shared_dedupe_scope(self, store, sample_rows):
        """Several worker threads claim rows simultaneously; the scope ledger
        must hand each unique item to exactly one writer."""
        _start(store)
        results = []

        def worker(chunk):
            results.append(store.append_rows('r1', 'n1', chunk, dedupe_scope='sig'))

        threads = [threading.Thread(target=worker, args=(sample_rows,)) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        total_kept = sum(k for k, _ in results)
        total_dropped = sum(d for _, d in results)
        # 4 workers × 5 rows: exactly the 4 unique items survive somewhere,
        # everything else loses either the shared claim or its own in-batch
        # duplicate (row 3 mirrors row 0 in every worker's copy).
        assert total_kept == 4
        assert total_dropped == 16
        assert store.row_count('r1', 'n1') == 4

    def test_parallel_claims_are_atomic(self, store):
        winners = []

        def claim(i):
            winners.append(store.claim_item('race', 'same-key', f'r{i}'))

        threads = [threading.Thread(target=claim, args=(i,)) for i in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert sum(1 for w in winners if w) == 1


# ─── run duration ────────────────────────────────────────────────────────


class TestRunDuration:
    def test_duration_is_finished_minus_started(self, store):
        assert store._duration_seconds('2026-10-06T04:00:00', '2026-10-06T04:01:30') == 90

    def test_an_open_run_has_no_duration(self, store):
        # finished_at is null while a run is still in flight → no fabricated number.
        assert store._duration_seconds('2026-10-06T04:00:00', None) is None
        assert store._duration_seconds(None, '2026-10-06T04:01:00') is None

    def test_a_missing_or_unparseable_stamp_is_not_a_duration(self, store):
        assert store._duration_seconds('', '') is None
        assert store._duration_seconds('garbage', '2026-10-06T04:00:00') is None

    def test_a_resumed_run_measures_total_wall_time(self, store):
        # A 继续 never refreshes started_at, so duration spans every attempt, not just the last.
        store.start_run('r1', 'wf', 'fp')
        store._execute("UPDATE runs SET started_at = '2026-10-06T04:00:00' WHERE run_id = 'r1'")
        store.finish_run('r1', 'completed')
        store._execute("UPDATE runs SET finished_at = '2026-10-06T04:05:00' WHERE run_id = 'r1'")
        assert store.get_run('r1')['duration_seconds'] == 300

    def test_list_and_get_report_a_finished_run_duration(self, store):
        store.start_run('r1', 'wf', 'fp')
        store.finish_run('r1', 'completed')
        got = store.get_run('r1')
        rows = store.list_resumable(include_finished=True)
        assert got['duration_seconds'] == rows[0]['duration_seconds']
        # A run started and finished within the same second reports 0, not None — it IS closed.
        assert got['duration_seconds'] == 0

    def test_get_run_reports_each_nodes_wall_time(self, store):
        _start(store)
        store.begin_node('r1', 'slow', 'source')
        store.begin_node('r1', 'open', 'process')  # never finished → still in flight
        store.finish_node('r1', 'slow', NODE_DONE)
        store._execute(
            "UPDATE node_runs SET started_at = '2026-10-06T04:00:00', finished_at = '2026-10-06T04:02:15' "
            "WHERE run_id = 'r1' AND node_id = 'slow'"
        )
        nodes = {n['node_id']: n for n in store.get_run('r1')['nodes']}
        assert nodes['slow']['duration_seconds'] == 135
        # An unfinished node has no wall time yet — a dash on the card, never a fabricated 0.
        assert nodes['open']['duration_seconds'] is None


# ─── persisted run console (断点之后仍可查阅的日志) ──────────────────────


def _log_row(line, ts='2026-10-06T04:00:00', wf_idx=0, wf_name='', level='info'):
    """One ``(ts, wf_idx, wf_name, level, line)`` row in ``append_log``'s order."""
    return (ts, wf_idx, wf_name, level, line)


class TestRunLog:
    def test_append_returns_the_count_and_is_a_noop_when_empty(self, store):
        _start(store)
        assert store.append_log('r1', []) == 0
        assert store.append_log('r1', [_log_row('a'), _log_row('b')]) == 2

    def test_seq_is_contiguous_across_flushes_and_never_collides(self, store):
        """A flush is a batch, not one row — so ``MAX(seq)+1`` must carry across calls.

        The console is written every N lines and again at the run's end; if each batch
        restarted at 0 the ``(run_id, seq)`` PK would silently ``INSERT OR REPLACE``
        earlier lines away and the viewer would show a truncated run.
        """
        _start(store)
        store.append_log('r1', [_log_row('a'), _log_row('b'), _log_row('c')])
        store.append_log('r1', [_log_row('d'), _log_row('e')])
        got = store.read_log('r1', limit=100)
        assert [r['seq'] for r in got['rows']] == [0, 1, 2, 3, 4]
        assert [r['line'] for r in got['rows']] == ['a', 'b', 'c', 'd', 'e']

    def test_two_runs_do_not_share_a_seq_space(self, store):
        # The PK is (run_id, seq): seq restarts per run, so one run's rows never
        # displace another's, and a resumed run re-opening a row does not collide.
        _start(store, 'r1')
        _start(store, 'r2', name='wf2', fp='fp-b')
        store.append_log('r1', [_log_row('x'), _log_row('y')])
        store.append_log('r2', [_log_row('z')])
        assert [r['seq'] for r in store.read_log('r2', limit=10)['rows']] == [0]

    def test_read_is_chronological_and_reports_the_page_window(self, store):
        _start(store)
        store.append_log('r1', [_log_row(f'line-{i}') for i in range(5)])
        got = store.read_log('r1', limit=5)
        assert [r['line'] for r in got['rows']] == ['line-0', 'line-1', 'line-2', 'line-3', 'line-4']
        assert (got['min_seq'], got['max_seq']) == (0, 4)
        assert got['has_more'] is False

    def test_has_more_and_before_seq_walk_older_without_gaps(self, store):
        """“加载更早” hands back the smallest seq it saw as the next ``before_seq``.

        Fetching the newest page then paging backward must reproduce the whole log in
        order with neither a repeated line nor a dropped one — the limit is what makes
        this a page rather than a full read, so it is exercised below the row count.
        """
        _start(store)
        store.append_log('r1', [_log_row(f'l{i}') for i in range(7)])
        newest = store.read_log('r1', limit=3)
        assert [r['line'] for r in newest['rows']] == ['l4', 'l5', 'l6']
        assert newest['has_more'] is True
        older = store.read_log('r1', limit=3, before_seq=newest['min_seq'])
        assert [r['line'] for r in older['rows']] == ['l1', 'l2', 'l3']
        oldest = store.read_log('r1', limit=3, before_seq=older['min_seq'])
        assert [r['line'] for r in oldest['rows']] == ['l0']
        assert oldest['has_more'] is False

    def test_filters_on_wf_idx_level_and_substring(self, store):
        _start(store)
        store.append_log(
            'r1',
            [
                _log_row('抓取 三亚 完成', wf_idx=0, wf_name='微博', level='info'),
                _log_row('登录墙', wf_idx=0, wf_name='微博', level='error'),
                _log_row('抓取 海口 完成', wf_idx=1, wf_name='知乎', level='info'),
            ],
        )
        assert [r['line'] for r in store.read_log('r1', wf_idx=1)['rows']] == ['抓取 海口 完成']
        assert [r['line'] for r in store.read_log('r1', level='error')['rows']] == ['登录墙']
        assert [r['line'] for r in store.read_log('r1', q='三亚')['rows']] == ['抓取 三亚 完成']

    def test_search_text_is_bound_not_interpolated(self, store):
        """A query is user input reaching the WHERE clause — it must never be read as SQL, and
        now never as a pattern either.

        ``'`` is the injection case (the value is only ever a bound parameter, so it is inert);
        ``%``/``_`` are the LIKE-wildcard case — the search box promised a SUBSTRING, so the
        filter uses ``instr``, and a typed ``100%`` matches the literal text and nothing else.
        """
        _start(store)
        store.append_log('r1', [_log_row("has 'quote' and 100%"), _log_row('1000 行')])
        assert [r['line'] for r in store.read_log('r1', q="quote' and 100%")['rows']] == ["has 'quote' and 100%"]
        assert store.read_log('r1', q="') OR 1=1 --")['rows'] == []
        # LIKE would read the trailing ``%`` as "anything after 100" and wrongly return “1000 行”;
        # a substring test returns only the line that literally holds ``100%``.
        assert [r['line'] for r in store.read_log('r1', q='100%')['rows']] == ["has 'quote' and 100%"]

    def test_blank_level_and_name_fall_back_to_defaults(self, store):
        # Best-effort levels: the sink passes None for a line the handler could not
        # classify, and the column default keeps the viewer's filter usable.
        _start(store)
        store.append_log('r1', [(None, None, None, None, 'a line')])
        row = store.read_log('r1')['rows'][0]
        assert row['level'] == 'info'
        assert row['wf_name'] == ''

    def test_delete_run_and_purge_reclaim_the_log(self, store):
        # Storing every line (not a bounded tail) grows the DB, so the retention that
        # deletes a run must also drop its (potentially large) log — otherwise the
        # feature is a disk leak dressed as durability.
        _start(store, 'r1')
        store.append_log('r1', [_log_row('x'), _log_row('y')])
        assert store.stats()['run_log_lines'] == 2
        store.delete_run('r1')
        assert store.read_log('r1')['rows'] == []
        assert store.stats()['run_log_lines'] == 0
        _start(store, 'r2')
        store.append_log('r2', [_log_row('z')])
        store.finish_run('r2', RUN_COMPLETED)
        store._execute("UPDATE runs SET started_at = '2019-01-01T00:00:00' WHERE run_id = 'r2'")
        store.purge(keep_per_workflow=0, keep_days=30)
        assert store.read_log('r2')['rows'] == []

    def test_a_resumed_run_keeps_the_lines_from_both_attempts(self, store):
        """续跑 must not clear what the interrupted attempt already printed.

        The run_id is stable across a 继续, so append_log continues that run's seq; the
        whole point is that the console of an interrupted run stays reviewable afterwards.
        """
        _start(store, 'r1')
        store.append_log('r1', [_log_row('attempt-1 line')])
        store.finish_run('r1', RUN_INTERRUPTED)
        store.start_run('r1', 'wf', 'fp-a')
        store.append_log('r1', [_log_row('attempt-2 line')])
        assert [r['line'] for r in store.read_log('r1', limit=10)['rows']] == [
            'attempt-1 line',
            'attempt-2 line',
        ]


class TestRunQueue:
    """The waiting-run mirror: a restart must give back the parked requests, in order,
    or nothing at all — never a half-parsed body replayed into a worker thread."""

    @staticmethod
    def _entry(qid, name, nodes=1):
        return {
            'id': qid,
            'workflow_name': name,
            'nodes': nodes,
            'data': {'workflow_name': name, 'workflow': _wf()},
            'lang': 'zh',
            'queued_at': '2026-01-01T00:00:00',
        }

    def test_a_saved_queue_comes_back_in_order(self, store):
        store.save_queue([self._entry('a', 'first'), self._entry('b', 'second'), self._entry('c', 'third')])
        got = store.load_queue()
        assert [e['id'] for e in got] == ['a', 'b', 'c']
        assert [e['workflow_name'] for e in got] == ['first', 'second', 'third']

    def test_replacing_a_queue_leaves_no_stale_rows(self, store):
        store.save_queue([self._entry('a', 'x'), self._entry('b', 'y')])
        store.save_queue([self._entry('c', 'z')])
        assert [e['id'] for e in store.load_queue()] == ['c']

    def test_clearing_writes_an_empty_mirror(self, store):
        store.save_queue([self._entry('a', 'x')])
        store.save_queue([])
        assert store.load_queue() == []

    def test_a_corrupt_payload_row_is_skipped_not_resurrected(self, store):
        store.save_queue([self._entry('a', 'x'), self._entry('b', 'y')])
        # Simulate a disk row whose body cannot be parsed (a truncated write).
        store._conn.execute("UPDATE run_queue SET payload='{not json' WHERE id='b'")
        store._conn.commit()
        got = store.load_queue()
        assert [e['id'] for e in got] == ['a']


class TestPreflightSampleRows:
    """``sample_rows``: a preflight may only judge rows of the node's CURRENT definition.

    The sample is what lets a chart refuse a renamed column before the upstream is paid for; a
    record from a different fingerprint, a running node or a ``skipped`` one is not evidence.
    """

    @staticmethod
    def _settle(store, run_id, node_id, fingerprint, rows, status=NODE_DONE):
        store.begin_node(run_id, node_id, 'upload', fingerprint=fingerprint)
        store.append_rows(run_id, node_id, rows)
        store.finish_node(run_id, node_id, status)

    def test_matching_rows_are_returned_in_order(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', [{'a': 1}, {'a': 2}])
        run_id, rows = store.sample_rows('node-1', 'fp-1')
        assert run_id == 'r1'
        assert rows == [{'a': 1}, {'a': 2}]

    def test_another_fingerprint_is_not_evidence(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', [{'a': 1}])
        assert store.sample_rows('node-1', 'fp-other') == ('', [])

    def test_a_running_node_is_not_sampled(self, store):
        _start(store, 'r1')
        store.begin_node('r1', 'node-1', 'source', fingerprint='fp-1')
        store.append_rows('r1', 'node-1', [{'a': 1}])
        assert store.sample_rows('node-1', 'fp-1') == ('', [])

    def test_a_skipped_node_is_not_sampled(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', [{'a': 1}], status=NODE_SKIPPED)
        assert store.sample_rows('node-1', 'fp-1') == ('', [])

    def test_the_limit_is_applied_by_the_query(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', [{'n': index} for index in range(10)])
        run_id, rows = store.sample_rows('node-1', 'fp-1', limit=3)
        assert run_id == 'r1'
        assert rows == [{'n': 0}, {'n': 1}, {'n': 2}]

    def test_the_newest_settled_run_wins(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', [{'v': 'old'}])
        _start(store, 'r2')
        self._settle(store, 'r2', 'node-1', 'fp-1', [{'v': 'new'}])
        store._execute("UPDATE node_runs SET started_at='2000-01-01T00:00:00' WHERE run_id='r1'")
        run_id, rows = store.sample_rows('node-1', 'fp-1')
        assert run_id == 'r2'
        assert rows == [{'v': 'new'}]


class TestNodeSchema:
    """``node_schema``: the shape a settled node's table really had, pinned to its fingerprint.

    A downstream consumer validates its declared reads against this, so the three properties that
    matter are the same as a sample's: the current definition only, settled states only, and the
    newest attempt when several exist.
    """

    @staticmethod
    def _settle(store, run_id, node_id, fingerprint, columns, status=NODE_DONE):
        store.begin_node(run_id, node_id, 'upload', fingerprint=fingerprint)
        store.finish_node(run_id, node_id, status, schema=columns)

    def test_a_settled_shape_is_read_back_sorted_with_its_digest(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', ['B', 'A', 'A'])
        assert store.schemas_for({'node-1': 'fp-1'}) == {'node-1': ['A', 'B']}
        row = store._query('SELECT schema_hash FROM node_schema WHERE run_id = ? AND node_id = ?', ('r1', 'node-1'))
        assert row[0]['schema_hash'] == schema_digest(['A', 'B'])

    def test_another_fingerprint_is_not_evidence(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', ['A'])
        assert store.schemas_for({'node-1': 'fp-other'}) == {}

    def test_the_newest_settled_run_wins(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', ['OLD'])
        _start(store, 'r2')
        self._settle(store, 'r2', 'node-1', 'fp-1', ['NEW'])
        assert store.schemas_for({'node-1': 'fp-1'}) == {'node-1': ['NEW']}

    def test_an_empty_shape_does_not_erase_the_previous_one(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', ['A'])
        store.begin_node('r1', 'node-1', 'upload', fingerprint='fp-1')
        store.finish_node('r1', 'node-1', NODE_FAILED, schema=[])
        assert store.schemas_for({'node-1': 'fp-1'}) == {'node-1': ['A']}

    def test_a_stale_begin_drops_the_shape(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', ['A'])
        assert store.begin_node('r1', 'node-1', 'upload', fingerprint='fp-2') is True
        assert store.schemas_for({'node-1': 'fp-1'}) == {}
        assert store.schemas_for({'node-1': 'fp-2'}) == {}

    def test_a_running_or_skipped_node_is_not_evidence(self, store):
        _start(store, 'r1')
        store.begin_node('r1', 'node-1', 'upload', fingerprint='fp-1')
        assert store.schemas_for({'node-1': 'fp-1'}) == {}
        store.finish_node('r1', 'node-1', NODE_SKIPPED, schema=['A'])
        assert store.schemas_for({'node-1': 'fp-1'}) == {}

    def test_invalidate_and_delete_release_it(self, store):
        _start(store, 'r1')
        self._settle(store, 'r1', 'node-1', 'fp-1', ['A'])
        assert store.invalidate_nodes('r1', ['node-1']) == 1
        assert store.schemas_for({'node-1': 'fp-1'}) == {}
        self._settle(store, 'r1', 'node-1', 'fp-1', ['A'])
        counts = store.delete_run('r1')
        assert counts['node_schema'] == 1
        assert store.schemas_for({'node-1': 'fp-1'}) == {}
