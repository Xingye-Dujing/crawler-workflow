"""Every (platform, mode) pair of the crawl matrix, driven to its crawler method.

`capabilities.registry.CAPABILITIES` is the only answer to "what can this platform collect", and 24
pairs ride on it. Until now every fake crawler in the suite defined ``search`` and nothing else, so
the six “某作者的作品” modes and the 热榜 mode had never been *dispatched* anywhere: a node that
called ``search()`` with the author dropped, or lost ``board=``, or sent the creator's handle under
a keyword key, would have passed the whole fast tier — the rows it fakes come back either way, and
an author crawl mistaken for a keyword crawl is a different answer with the same shape.

What is asserted is the routing and the arguments, per pair:

* the crawler METHOD executed is the one the matrix names (``mode.handler``),
* the kwargs that arrived are exactly the ones the matrix builds for that mode — no key renamed,
  dropped, or quietly defaulted at the executor,
* and the node still yields its rows, so a refusal (the fake raising) is not scored as success.

Two of those legs are not the same code path, and the file follows that: a ``comments`` mode is not
a crawler method at all — the executor routes it to ``_execute_comment_node``, which drives
``CommentSession.walk(platform, …)`` over the node's pasted links — so those pairs assert they reach
*that* engine with their own links and never touch the crawler. The third test then checks, for every
pair, that the name the matrix points at exists where the executor will look for it.

Four further sections close the holes that stayed open once every pair was dispatched at all. A node
with a stored cursor never reached an author or 热榜 handler; the fake always filled a select with its
FIRST option, so bilibili's ``board='ranking'`` got nowhere near the executor; a required field was
never checked for being *non-empty*, so an author platform added without a row in ``_SAMPLES`` would
have dispatched ``author=''`` and stayed green; and the two ways a hot mode differs from its own name
went unasserted — a site that publishes exactly one list must not be handed a ``board`` argument at
all, and the one board measured answering an anonymous browser must not make the canvas ask for a
cookie.

Everything is offline: the crawler is a scripted recorder, no browser and no network.
"""

import capabilities.registry as capabilities
import pytest
from selenium.common.exceptions import WebDriverException

from crawlers.core.crawler import UNDER_TARGET, as_index

pytestmark = pytest.mark.api


@pytest.fixture(autouse=True)
def _forward_executor_seams(monkeypatch):
    """The crawl executor's seams now live in its plugin.

    These tests were written against ``app.get_crawler``/``app.add_log``; this forwards a
    call-time lookup so an existing patch of the app module still reaches the executor.
    """
    import app as app_module
    from executor_seams import forward
    from nodes.executors import source

    forward(monkeypatch, source, 'get_crawler', app_module)
    forward(monkeypatch, source, 'add_log', app_module)


def _comment_plugin():
    """The comment executor — a ``comments`` mode is routed to it, not to a crawler method."""
    from nodes.executors import comment

    return comment


def _source_plugin():
    """The source executor — every crawl method call goes through it."""
    from nodes.executors import source

    return source


#: A value that survives each platform's own parser, per field key + platform.
_SAMPLES = {
    ('author', 'zhihu'): 'https://www.zhihu.com/people/abc',
    ('author', 'weibo'): 'https://weibo.com/u/6302837173',
    ('author', 'bilibili'): 'https://space.bilibili.com/546195',
    ('author', 'douyin'): 'MS4wLjABAAAAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx',
    ('author', 'youtube'): '@NASA',
    ('author', 'twitter'): '@NASA',
    ('urls', 'zhihu'): 'https://www.zhihu.com/question/1/answer/2',
    ('urls', 'weibo'): 'https://weibo.com/123/AbCdEf',
    ('urls', 'xiaohongshu'): 'https://www.xiaohongshu.com/explore/abc',
    ('urls', 'wechat'): 'https://mp.weixin.qq.com/s/xyz',
    ('urls', 'bilibili'): 'https://www.bilibili.com/video/BV1xx411c7mD',
    ('urls', 'douyin'): 'https://www.douyin.com/video/7665683746674183459',
    ('urls', 'youtube'): 'https://www.youtube.com/watch?v=abc',
    ('urls', 'twitter'): 'https://x.com/nasa/status/1234567890',
    ('urls', 'hongguo'): 'https://hongguoduanju.com/detail?series_id=7696074722013875224',
}

_ROWS = [{'标题': f'条目{i}', '链接': f'https://example.com/{i}'} for i in range(1, 4)]


class _NoBrowser:
    """Stand-in for the WebDriver the comment engine is handed.

    `CommentSession(driver)` is constructed before the first link is read, so
    without *any* attribute named `driver` the recorder would blow up inside the
    session's own constructor — and a real Chrome is exactly what this file
    promises not to start.
    """


class _RecordingCrawler:
    """Any handler the matrix points at is recorded; nothing is crawled for real.

    Every method answers the same way and the call log is class-level, so a test reads
    exactly one entry — and a node that quietly reached a *second* method is visible.
    """

    calls = []

    def __init__(self, *args, **kwargs):
        self._sink = None
        self.driver = _NoBrowser()

    def set_sink(self, sink):
        self._sink = sink

    def set_cursor_sink(self, sink):
        pass

    def seed(self, saved):
        pass

    def close(self):
        pass

    @property
    def login_wall(self):
        return False

    def _answer(self, name, kwargs):
        type(self).calls.append((name, dict(kwargs)))
        kept = []
        for item in _ROWS:
            if self._sink is None or self._sink(item):
                kept.append(item)
        return kept

    def search(self, *args, **kwargs):
        return self._answer('search', kwargs)

    def author(self, *args, **kwargs):
        return self._answer('author', kwargs)

    def hot(self, *args, **kwargs):
        return self._answer('hot', kwargs)

    def comments(self, *args, **kwargs):
        return self._answer('comments', kwargs)

    def posts_body(self, *args, **kwargs):
        return self._answer('posts_body', kwargs)


class _AdvancingCrawler(_RecordingCrawler):
    """A fake that reports where it got to, the way every real handler does.

    `Crawler.mark_position` merges what changed and pushes the whole position into
    the sink the executor installed (`_source_stream`'s cursor sink → the store).
    Copying that shape is what lets the resume test below read BOTH halves of the
    contract from one run: the position the last attempt stored must arrive as the
    ``resume`` argument, and the position this attempt reached must land back in the
    store so the next 继续 starts there. A recorder that swallowed the sink could
    only ever prove the first half.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._cursor = {}
        self._cursor_sink = None

    def set_cursor_sink(self, sink):
        self._cursor_sink = sink

    def mark_position(self, **position):
        self._cursor.update(position)
        if self._cursor_sink is not None:
            self._cursor_sink(dict(self._cursor))

    def _answer(self, name, kwargs):
        kept = super()._answer(name, kwargs)
        # Real crawlers count ON from the position they were handed — `resume_of`
        # plus `as_index` in every platform module — so a fake that started from
        # zero would hide an ignored cursor instead of exposing it.
        start = as_index((kwargs.get('resume') or {}).get('item_index'))
        self.mark_position(item_index=start + len(kept), done=len(kept))
        return kept


@pytest.fixture
def recorder(app_module, monkeypatch):
    _RecordingCrawler.calls = []

    def make(*a, **k):
        return _RecordingCrawler()

    monkeypatch.setattr(app_module, 'get_crawler', make)
    # A ``comments`` mode is routed to the comment plugin, which resolves ``get_crawler`` in its
    # own module: both doors are stubbed so the fixture means the same thing whichever path runs.
    monkeypatch.setattr(_comment_plugin(), 'get_crawler', make)
    # The comment engine walks its links under `while execution_state['running']`, so
    # with the flag cleared it returns an empty table without reaching a single
    # adapter — and the test below would read that as "no rows" rather than as the
    # run having been stopped. `setitem` rather than a bare assignment: this module
    # never takes the `client` fixture, so nothing else would put the flag back, and
    # a leaked `running=True` makes the server look busy to every later test — which
    # is how one matrix test here cost 400 failures and a 5-minute hang downstream.
    monkeypatch.setitem(app_module.execution_state, 'running', True)
    return _RecordingCrawler.calls


@pytest.fixture
def advancing(app_module, recorder, monkeypatch):
    """The recorder again, but the fake reports its position too (see `_AdvancingCrawler`).

    Re-patching on top of `recorder` rather than replacing it: that fixture owns the
    `running` flag restore, and a source crawl that saw the flag cleared returns an
    empty table — which the resume test below would read as "the crawl produced
    nothing" instead of as the run having been stopped.
    """
    monkeypatch.setattr(app_module, 'get_crawler', lambda *a, **k: _AdvancingCrawler())
    monkeypatch.setattr(_comment_plugin(), 'get_crawler', lambda *a, **k: _AdvancingCrawler())
    return recorder


#: What an interrupted attempt left in `node_runs.cursor_json`. The shape is the
#: one `Crawler.mark_position` writes and every platform handler reads back.
_STORED_CURSOR = {'item_index': 42, 'done': 42}


@pytest.fixture
def stopped_run(tmp_path):
    """A real run record whose source node stopped at a stored position.

    The store is not a stub because the thing under test is the hand-off between two
    real components: `app.py` reads the cursor through `RunStore.get_cursor`, so a
    mock that answered the shape the test expected would also pass when the executor
    looked in the wrong column, for the wrong node, or not at all.
    """
    from services.runs.store import RunStore

    store = RunStore(str(tmp_path / 'dispatch-resume.db'))
    store.start_run('r-dispatch', 'dispatch', 'fp-canvas', headless=True)
    store.begin_node('r-dispatch', 'node-1', 'source', title='采集', fingerprint='fp-node')
    store.save_cursor('r-dispatch', 'node-1', dict(_STORED_CURSOR))
    assert store.get_cursor('r-dispatch', 'node-1') == _STORED_CURSOR, 'the fixture must store what it claims'
    return store


def _pairs(handlers=None, exclude=None):
    """(platform, mode key) for the matrix's modes, split by which path they take.

    A ``comments`` mode is not a crawler method: `_execute_source_node` hands it to
    the comment engine (app.py's ``mode.handler == 'comments'`` branch), so it gets
    its own test below rather than a false expectation of a crawler call.
    """
    out = []
    for cap in capabilities.CAPABILITIES:
        for mode in cap.modes:
            if handlers is not None and mode.handler not in handlers:
                continue
            if exclude is not None and mode.handler in exclude:
                continue
            out.append(pytest.param(cap.platform, mode.key, id=f'{cap.platform}-{mode.key}'))
    return out


def _params_for(platform, mode):
    """What the panel would have stored: matrix defaults, the chosen mode, and a
    parseable value per field.

    ``collect`` is not decoration — without it the node asks for nothing and
    `mode_for` answers the platform's FIRST mode, which is precisely the fallback
    that makes an author node run a keyword search.
    """
    params = dict(capabilities.declared_defaults(platform))
    params[capabilities.MODE_KEY] = mode.key
    for field in mode.fields:
        sample = _SAMPLES.get((field.key, platform))
        if sample is not None:
            params[field.key] = sample
        elif field.key == 'keyword':
            params['keyword'] = '矩阵测试'
        elif field.control == 'select' and field.options:
            params[field.key] = field.options[0][0]
    return params


@pytest.mark.parametrize('platform,mode_key', _pairs(exclude={'comments'}))
def test_a_mode_reaches_the_handler_the_matrix_names(app_module, recorder, platform, mode_key):
    mode = capabilities.mode_for(platform, mode_key)
    assert mode is not None, f'{platform}/{mode_key} is in CAPABILITIES but not resolvable'
    params = _params_for(platform, mode)
    node = {'id': 'node-1', 'type': 'source', 'title': '采集', 'params': params, 'platform': platform}

    rows = _source_plugin().execute_source_node(node, headless=True, ctx=None)

    assert rows, f'{platform}/{mode_key} produced nothing, so the dispatch below proves nothing'
    assert len(recorder) == 1, f'{platform}/{mode_key} reached {len(recorder)} crawler methods: {recorder}'
    called, kwargs = recorder[0]
    assert called == mode.handler, f'{platform}/{mode_key} must run {mode.handler}(), ran {called}()'

    expected = capabilities.crawl_kwargs(mode, params)
    missing = {k: v for k, v in expected.items() if k not in kwargs}
    assert not missing, f'{platform}/{mode_key} lost its arguments at the executor: {missing}'
    for key, value in expected.items():
        assert kwargs[key] == value, f'{platform}/{mode_key}: {key} arrived as {kwargs[key]!r}, not {value!r}'
    # `resume` is the executor's own addition — where the last attempt stopped.
    assert kwargs.get('resume') == {}, f'{platform}/{mode_key} sent a resume position unasked'
    extra = set(kwargs) - set(expected) - {'resume'}
    assert not extra, f'{platform}/{mode_key} was handed arguments the matrix never declared: {extra}'


@pytest.mark.parametrize('platform,mode_key', _pairs(handlers={'comments'}))
def test_a_comments_mode_reaches_the_comment_engine(app_module, recorder, monkeypatch, platform, mode_key):
    """“采集内容=评论” is a different engine, not a crawler method.

    The node must hand its pasted links to the comment engine and yield what comes
    back: a comments mode that quietly fell through to the platform's article crawl
    would return rows shaped like posts and still look green here — which is the
    failure this matrix exists to catch.
    """
    import crawlers.commenting.session as comments_module

    seen = []

    class _Session:
        """The engine's contract: the session answers ``walk(platform, url, limit)``.

        One method for every platform, exactly like the real ``CommentSession``: recording WHICH
        platform it was asked about is the assertion, because the dispatch used to be a
        string-built attribute name (``crawl_<platform>``) and a double with a ``__getattr__``
        could not tell a routing mistake from a working adapter.
        """

        def __init__(self, driver, log=None, **kwargs):
            self._log = log

        def walk(self, platform, url, limit):
            seen.append((platform, url, limit))
            return [{'评论ID': 'c1', '评论内容': '很好', '文章URL': url}], 'ok'

    monkeypatch.setattr(comments_module, 'CommentSession', _Session)
    _patch_harness(monkeypatch, seen)
    mode = capabilities.mode_for(platform, mode_key)
    params = _params_for(platform, mode)
    node = {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': platform}

    rows = _source_plugin().execute_source_node(node, headless=True, ctx=None)

    assert rows, f'{platform}/{mode_key} returned no comment rows'
    assert recorder == [], f'{platform}/{mode_key} also ran a crawler method: {recorder}'
    assert seen, f'{platform}/{mode_key} never reached the comment engine'
    dispatched, url, _limit = seen[0]
    assert dispatched == platform, f'{platform} comments answered with {dispatched}'
    assert url and url.strip() and platform in url.replace('x.com', 'twitter'), (
        f'{platform}/{mode_key} sent a link that is not its own: {url}'
    )


def test_a_harness_that_walked_short_names_the_gap(app_module, recorder, monkeypatch):
    """The comment engine's U1 gate reads ``end_reason`` BY ATTRIBUTE.

    A browser adapter never sets it (absent → None → the gate is dormant for every
    platform but the one that declares a harness); a harness that stopped without
    the site attesting an end must fail the node — keeping its rows and offering
    继续 — never settle clean DONE over a thin table.
    """
    import crawlers.platforms.hongguo.crawler as hongguo_module

    class _ShortHarness:
        driver = None
        risk_blocked = False
        login_wall = False
        end_reason = UNDER_TARGET
        target_total = 99
        walk_counts = {'scanned': 99, 'kept': 1, 'refused': 0}

        def __init__(self, params=None, log=None, abort=None):
            pass

        def walk(self, platform, url, limit):
            return [{'评论ID': 'c1', '评论内容': '很好', '文章URL': url}], 'ok'

        def close(self):
            pass

    monkeypatch.setattr(
        hongguo_module.HongguoCrawler,
        'browserless_comment_harness',
        staticmethod(lambda **kw: _ShortHarness()),
    )
    mode = capabilities.mode_for('hongguo', 'comments')
    params = _params_for('hongguo', mode)
    node = {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': 'hongguo'}
    with pytest.raises(ValueError) as caught:
        _source_plugin().execute_source_node(node, headless=True, ctx=None)
    message = str(caught.value)
    assert '99' in message, f'the refusal must quote the site-attested total: {message}'
    assert recorder == [], 'a comments node must never fall through to the crawler'


def test_a_drama_the_client_would_not_open_is_named_at_the_end(app_module, recorder, monkeypatch):
    """A skipped drama is refused by name, and the rows that DID harvest stay.

    The client's boards answer to a ranking of their own, so a feed of several dramas can
    legitimately open all but one. “新增 N 条（正常）” over the missing one was the bug:
    the node settled DONE on a table with a hole in it. Reading ``skipped_targets`` BY
    ATTRIBUTE keeps this gate dormant for every platform whose adapter has no such list.
    """
    import crawlers.platforms.hongguo.crawler as hongguo_module

    class _SkippingHarness:
        driver = None
        risk_blocked = False
        login_wall = False
        end_reason = None
        target_total = 0
        walk_counts = {}
        skipped_targets = ['甲剧', '乙剧']

        def __init__(self, params=None, log=None, abort=None):
            pass

        def walk(self, platform, url, limit):
            return [{'评论ID': 'c1', '评论内容': '很好', '文章URL': url}], 'ok'

        def close(self):
            pass

    monkeypatch.setattr(
        hongguo_module.HongguoCrawler,
        'browserless_comment_harness',
        staticmethod(lambda **kw: _SkippingHarness()),
    )
    mode = capabilities.mode_for('hongguo', 'comments')
    params = _params_for('hongguo', mode)
    params['urls'] = 'https://hongguoduanju.com/detail?series_id=7696063528179878937'
    node = {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': 'hongguo'}
    with pytest.raises(ValueError) as caught:
        _source_plugin().execute_source_node(node, headless=True, ctx=None)
    message = str(caught.value)
    assert '甲剧' in message and '乙剧' in message, f'the refusal must name the dramas it skipped: {message}'
    assert recorder == [], 'a comments node must never fall through to the crawler'


def test_a_row_total_that_masks_a_short_episode_is_still_refused(app_module, recorder, monkeypatch):
    """The gate reads the harness's own missing count, not just rows-vs-total.

    A comment table carries reply rows that no episode's printed ``total`` includes, so
    "kept at least as many rows as the site counted" can be literally true while an episode
    came home with 20 of its 698. That is the difference between a short table and a node
    that settles DONE, and a false license here is the bug this repo already refused twice.
    """
    import crawlers.platforms.hongguo.crawler as hongguo_module

    class _MaskingHarness:
        driver = None
        risk_blocked = False
        login_wall = False
        end_reason = UNDER_TARGET
        target_total = 1
        shortfall = 500
        walk_counts = {'scanned': 520, 'kept': 520, 'refused': 0}
        skipped_targets = []

        def __init__(self, params=None, log=None, abort=None):
            pass

        def walk(self, platform, url, limit):
            return [{'评论ID': f'c{i}', '评论内容': f'评{i}', '文章URL': url} for i in range(20)], 'ok'

        def close(self):
            pass

    monkeypatch.setattr(
        hongguo_module.HongguoCrawler,
        'browserless_comment_harness',
        staticmethod(lambda **kw: _MaskingHarness()),
    )
    mode = capabilities.mode_for('hongguo', 'comments')
    params = _params_for('hongguo', mode)
    params['urls'] = 'https://hongguoduanju.com/detail?series_id=7696063528179878937'
    node = {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': 'hongguo'}
    with pytest.raises(ValueError) as caught:
        _source_plugin().execute_source_node(node, headless=True, ctx=None)
    message = str(caught.value)
    assert '520' in message, f'the refusal quotes what the table holds: {message}'
    # The denominator is the rows in hand PLUS the gap the harness named. Printing the site's
    # own per-episode total here would read “采到 20/1 条就停了” — a sentence that convicts
    # the node with arithmetic nobody can audit, and the 500-comment hole never appears.
    assert '20/520' in message, f'the refusal must print have/want as one auditable fraction: {message}'
    assert '20/1 ' not in message and '20/1\n' not in message, message


def test_a_fed_drama_name_reaches_the_harness_not_the_domain_router(app_module, recorder, monkeypatch):
    """The comment router sorts its input by DOMAIN — and obeys the matrix when a mode
    declares that a line may also be a plain NAME. 红果 harvests inside the desktop client,
    whose own boards answer to a title; dropping every 剧名 as an "unsupported link" would
    have left the name-fed walk unreachable through the engine that owns it."""
    seen = []
    _patch_harness(monkeypatch, seen)
    mode = capabilities.mode_for('hongguo', 'comments')
    params = _params_for('hongguo', mode)
    params['urls'] = '聚宝仙盆之杂灵根才是真BOSS'
    node = {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': 'hongguo'}

    rows = _source_plugin().execute_source_node(node, headless=True, ctx=None)

    assert rows, 'a name-fed drama is an input, not a dropped line'
    assert seen and seen[0][1] == '聚宝仙盆之杂灵根才是真BOSS', f'reached the harness as {seen}'


def test_a_tail_refusal_leaves_the_cursor_behind_the_hole_it_named(app_module, recorder, monkeypatch, tmp_path):
    """“继续” must be able to pay what the skip refusal promises — which a pre-written cursor could not.

    The position used to be recorded *before* each target, so a full pass left it at
    ``len(urls)-1``: resuming a feed that skipped drama 2 of 3 re-walked the LAST drama only, a
    fresh harness reported no skips at all, both tail gates slept, and the node settled DONE over
    a table permanently missing that drama — while the console had promised it would be collected.
    A real store sits under this because the thing under test is the hand-off between attempts.
    """
    import crawlers.platforms.hongguo.crawler as hongguo_module
    from services.runs.store import RunStore

    urls = [f'https://hongguoduanju.com/detail?series_id={7696063528179878930 + i}' for i in range(3)]
    seen = []
    # The hole opens once, on the first attempt only: the resume must find the second drama there.
    state = {'skip_second': True}

    class _HoleHarness:
        driver = None
        risk_blocked = False
        login_wall = False
        end_reason = None
        target_total = 0
        shortfall = 0
        walk_counts = {}

        def __init__(self, params=None, log=None, abort=None):
            self.skipped_targets = []

        def walk(self, platform, url, limit):
            seen.append(url)
            if url == urls[1] and state['skip_second']:
                state['skip_second'] = False
                self.skipped_targets.append('乙剧')
                self.end_reason = UNDER_TARGET
                return [], 'dead'
            # Reset deliberately: the cursor must stay pinned at the hole even when the
            # following target comes back clean, so this fake must not inherit the real
            # harness's sticky ``end_reason`` and make the assertion pass by accident.
            self.end_reason = None
            return [{'平台': 'hongguo', '评论ID': f'c-{url}', '评论内容': '很好', '文章URL': url}], 'ok'

        def close(self):
            pass

    monkeypatch.setattr(
        hongguo_module.HongguoCrawler,
        'browserless_comment_harness',
        staticmethod(lambda **kw: _HoleHarness()),
    )
    monkeypatch.setattr(app_module, 'add_log', lambda _m: None)
    monkeypatch.setattr(_comment_plugin(), 'add_log', lambda _m: None)
    mode = capabilities.mode_for('hongguo', 'comments')
    params = _params_for('hongguo', mode)
    params['urls'] = '\n'.join(urls)
    node = {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': 'hongguo'}

    store = RunStore(str(tmp_path / 'hole.db'))
    store.start_run('r-hole', 'holewf', 'fp-hole', headless=True)
    store.begin_node('r-hole', 'node-1', 'source', title='评论', fingerprint='fp-node')
    ctx = {'store': store, 'run_id': 'r-hole', 'fingerprints': {'node-1': 'fp-node'}, 'skipped_seen': {}}

    with pytest.raises(ValueError) as caught:
        _comment_plugin().execute_comment_node(node, headless=True, ctx=ctx)
    assert '乙剧' in str(caught.value), f'the refusal names the drama it could not open: {caught.value}'
    cursor = store.get_cursor('r-hole', 'node-1')
    assert cursor.get('url_index') == 1, f'the position may only rest past inputs this node PROVED complete: {cursor}'

    # 继续: the hole is closed now, and the replay must re-walk BOTH the skipped drama and
    # everything after it — never start from the end of the list.
    seen.clear()
    rows = _comment_plugin().execute_comment_node(node, headless=True, ctx=dict(ctx, resume=True))
    assert seen == urls[1:], f'继续 re-walked {seen}, expected only the unproven tail {urls[1:]}'
    # Three, not four: the re-walk of the THIRD drama re-files nothing, because the ledger
    # already owns that comment. The replay costs the player its time and never costs the table
    # a duplicate row — which is what makes rewinding the cursor safe to do at all.
    assert len(rows) == 3, f'expected the two kept rows plus the closed hole: {rows}'
    assert [str(r['评论ID']) for r in rows].count(f'c-{urls[2]}') == 1, f'the replay double-stored: {rows}'


def test_an_ok_walk_that_names_itself_unproven_still_pins_the_cursor(app_module, recorder, monkeypatch, tmp_path):
    """The 小红书 shape: the walk returns ``ok`` with rows it read, and says the thread was not proven.

    A short table used to be an ``ok`` like any other, so the cursor stepped over the hole and 继续
    never re-entered that note. ``skipped_targets`` is the executor's existing door for exactly this
    (CatBus/红果 use it too), so the same rule is pinned here for the browser walks.
    """
    import crawlers.platforms.hongguo.crawler as hongguo_module
    from services.runs.store import RunStore

    urls = [f'https://hongguoduanju.com/detail?series_id={7696063528179878930 + i}' for i in range(3)]
    seen = []
    state = {'unproven_second': True}

    class _HoleHarness:
        driver = None
        risk_blocked = False
        login_wall = False
        end_reason = None
        target_total = 0
        shortfall = 0
        walk_counts = {}

        def __init__(self, params=None, log=None, abort=None):
            self.skipped_targets = []

        def walk(self, platform, url, limit):
            seen.append(url)
            if url == urls[1] and state['unproven_second']:
                state['unproven_second'] = False
                # OK, with the row it did read — only the cursor verdict is "not proven".
                self.skipped_targets.append(url)
                return [{'平台': 'hongguo', '评论ID': f'c-{url}', '评论内容': '很好', '文章URL': url}], 'ok'
            return [{'平台': 'hongguo', '评论ID': f'c-{url}', '评论内容': '很好', '文章URL': url}], 'ok'

        def close(self):
            pass

    monkeypatch.setattr(
        hongguo_module.HongguoCrawler,
        'browserless_comment_harness',
        staticmethod(lambda **kw: _HoleHarness()),
    )
    monkeypatch.setattr(app_module, 'add_log', lambda _m: None)
    monkeypatch.setattr(_comment_plugin(), 'add_log', lambda _m: None)
    mode = capabilities.mode_for('hongguo', 'comments')
    params = _params_for('hongguo', mode)
    params['urls'] = '\n'.join(urls)
    node = {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': 'hongguo'}

    store = RunStore(str(tmp_path / 'unproven.db'))
    store.start_run('r-unproven', 'unprovenwf', 'fp-u', headless=True)
    store.begin_node('r-unproven', 'node-1', 'source', title='评论', fingerprint='fp-u')
    ctx = {'store': store, 'run_id': 'r-unproven', 'fingerprints': {'node-1': 'fp-u'}, 'skipped_seen': {}}

    with pytest.raises(ValueError) as caught:
        _comment_plugin().execute_comment_node(node, headless=True, ctx=ctx)
    assert urls[1] in str(caught.value), f'the refusal names the link it could not prove: {caught.value}'
    cursor = store.get_cursor('r-unproven', 'node-1')
    assert cursor.get('url_index') == 1, f'an ok-but-unproven link may not advance the cursor: {cursor}'

    seen.clear()
    _comment_plugin().execute_comment_node(node, headless=True, ctx=dict(ctx, resume=True))
    assert seen == urls[1:], f'继续 re-walked {seen}, expected the unproven tail {urls[1:]}'


def test_a_dead_browser_fails_the_node_and_pins_the_cursor(app_module, monkeypatch, tmp_path):
    """A WebDriverException used to be counted as a "dead link" and the node settled DONE:
    no 继续 entry, so the cursor hole it pinned was never re-walked. It is OUR browser
    failing, not a site answering, so the node must be PARTIAL/resumable."""
    import crawlers.platforms.hongguo.crawler as hongguo_module
    from services.runs.store import RunStore

    urls = [f'https://hongguoduanju.com/detail?series_id={7696063528179878930 + i}' for i in range(3)]
    seen = []

    class _DeadHarness:
        driver = None
        risk_blocked = False
        login_wall = False
        end_reason = None
        target_total = 0
        shortfall = 0
        walk_counts = {}

        def __init__(self, params=None, log=None, abort=None):
            self.skipped_targets = []

        def walk(self, platform, url, limit):
            seen.append(url)
            raise WebDriverException('invalid session id')

        def close(self):
            pass

    monkeypatch.setattr(
        hongguo_module.HongguoCrawler,
        'browserless_comment_harness',
        staticmethod(lambda **kw: _DeadHarness()),
    )
    monkeypatch.setattr(app_module, 'add_log', lambda _m: None)
    monkeypatch.setattr(_comment_plugin(), 'add_log', lambda _m: None)
    mode = capabilities.mode_for('hongguo', 'comments')
    params = _params_for('hongguo', mode)
    params['urls'] = '\n'.join(urls)
    node = {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': 'hongguo'}

    store = RunStore(str(tmp_path / 'dead-browser.db'))
    store.start_run('r-dead', 'deadwf', 'fp-dead', headless=True)
    store.begin_node('r-dead', 'node-1', 'source', title='评论', fingerprint='fp-node')
    ctx = {'store': store, 'run_id': 'r-dead', 'fingerprints': {'node-1': 'fp-node'}, 'skipped_seen': {}}
    # The comment loop only walks while the run is live; a leaked False would return an
    # empty table and the refusal this case is about would never be reached.
    monkeypatch.setitem(app_module.execution_state, 'running', True)
    monkeypatch.setitem(app_module.execution_state, 'stopping', False)

    with pytest.raises(ValueError) as caught:
        _comment_plugin().execute_comment_node(node, headless=True, ctx=ctx)
    assert urls[0] in str(caught.value), caught.value
    assert len(seen) == 1, f'a dead driver kept walking the rest of the batch: {seen}'
    cursor = store.get_cursor('r-dead', 'node-1') or {}
    assert cursor.get('url_index', 0) == 0, f'the cursor advanced over a browser fault: {cursor}'


@pytest.mark.parametrize('platform,mode_key', _pairs())
def test_the_matrix_offers_no_mode_that_cannot_be_dispatched(platform, mode_key):
    """A handler the runtime cannot reach is a refusal at crawl time, not a fallback.

    Two names to look up, because a mode points at one of two places: a non-comment
    handler is a METHOD ON THE CRAWLER CLASS, while “评论” is a WALK IN THE REGISTRY
    (``crawlers.commenting.walks``, one entry per platform package). The second half matters
    more than the first: `core.refs.platform_for` routes a link by domain, so a platform
    added there — or to the matrix — without writing its reader used to hand every
    unlisted link to the Zhihu parser, reporting whatever came back as that site's
    comments. Now the walker raises `comment.noAdapter`; this test raises earlier,
    while nothing has been crawled.
    """
    from crawlers import CRAWLERS
    from crawlers.commenting import walks

    mode = capabilities.mode_for(platform, mode_key)
    if mode.handler == 'comments':
        target = walks.walk_for(platform)
        named = f'walks.walk_for({platform!r})'
        if target is None:
            # The second door a comments mode may legitimately point at: a platform
            # whose comment crawl runs no browser declares a harness factory on its
            # registry class (红果短剧 — docs/crawler_notes.md). Either name existing
            # is dispatchable; neither is the matrix pointing at nothing.
            target = getattr(CRAWLERS.get(platform), 'browserless_comment_harness', None)
            named = f'{platform}.browserless_comment_harness()'
    else:
        crawler_class = CRAWLERS.get(platform)
        assert crawler_class is not None, f'{platform} is in the matrix but not in the crawler registry'
        target = getattr(crawler_class, mode.handler, None)
        named = f'{crawler_class.__name__}.{mode.handler}()'
    assert callable(target), f'{named} — the matrix points at a handler that does not exist'


# ─── Resume: the stored cursor reaches every handler ────────────────────


@pytest.mark.parametrize('platform,mode_key', _pairs(exclude={'comments'}))
def test_a_resumed_pair_is_handed_the_cursor_the_run_stored(app_module, advancing, stopped_run, platform, mode_key):
    """``resume`` is the executor's own argument, and it is the whole point of 继续.

    Only ``search`` ever had this pinned (``tests/api/test_cookie_expiry.py`` drives a
    fake whose only method is search), so an author or 热榜 crawl that ignored the
    stored position would have re-crawled from item zero on every 继续 — re-paying for
    rows already in the table — and the fast tier would have said nothing. The pair
    list is the matrix's own, not a chosen sample: what keys a position holds is each
    site's business (X identifies a row by its status id, bilibili's board pages by
    the cursor the server sent), so what is asserted here is that the executor hands
    over the stored dict untouched and nothing else.
    """
    mode = capabilities.mode_for(platform, mode_key)
    params = _params_for(platform, mode)
    node = {'id': 'node-1', 'type': 'source', 'title': '采集', 'params': params, 'platform': platform}
    ctx = {
        'store': stopped_run,
        'run_id': 'r-dispatch',
        'resume': True,
        'fingerprints': {'node-1': 'fp-node'},
        'skipped_seen': {},
    }

    rows = _source_plugin().execute_source_node(node, headless=True, ctx=ctx)

    assert rows, f'{platform}/{mode_key} produced nothing, so the cursor hand-off below proves nothing'
    assert len(advancing) == 1, f'{platform}/{mode_key} reached {len(advancing)} crawler methods: {advancing}'
    called, kwargs = advancing[0]
    assert called == mode.handler, f'{platform}/{mode_key} must run {mode.handler}(), ran {called}()'
    assert kwargs.get('resume') == _STORED_CURSOR, (
        f'{platform}/{mode_key} got resume={kwargs.get("resume")!r}, not the stored position '
        f'{_STORED_CURSOR!r} — 继续 would crawl this from the start'
    )
    # The user's own arguments still arrive beside it: a resume branch that rebuilt
    # the call would pass a "resume reaches the handler" check and still crawl the
    # wrong thing.
    for key, value in capabilities.crawl_kwargs(mode, params).items():
        assert kwargs[key] == value, f'{platform}/{mode_key}: {key} arrived as {kwargs[key]!r}, not {value!r}'
    # …and the position this attempt reached is stored for the NEXT one. Counting on
    # from 42 is the visible proof the handler really started there.
    assert stopped_run.get_cursor('r-dispatch', 'node-1') == {
        'item_index': _STORED_CURSOR['item_index'] + len(rows),
        'done': len(rows),
    }, f'{platform}/{mode_key} did not write its position back'
    assert stopped_run.row_count('r-dispatch', 'node-1') == len(rows)


# ─── The chosen option, not the first one ──────────────────────────────


def _select_cases():
    """(platform, mode, field, option value) for every option of every select the
    matrix hands to a crawler method.

    Enumerated from the matrix rather than written out, because the point is that
    *none* of them may be replaced on the way to the crawler — and a select added to
    a mode tomorrow has to be walked by this test without anyone remembering to add
    a case. ``format`` is deliberately absent: it is a FILE_FIELDS entry the
    executor reads for itself, never an argument of the crawl.
    """
    out = []
    for cap in capabilities.CAPABILITIES:
        for mode in cap.modes:
            if mode.handler == 'comments':
                continue
            for field in capabilities.crawler_fields(mode):
                for value, _label in field.options:
                    out.append(
                        pytest.param(
                            cap.platform,
                            mode.key,
                            field.key,
                            value,
                            id=f'{cap.platform}-{mode.key}-{field.key}={value}',
                        )
                    )
    return out


@pytest.mark.parametrize('platform,mode_key,field_key,option', _select_cases())
def test_the_option_the_user_picked_is_the_option_the_crawler_gets(
    app_module, recorder, platform, mode_key, field_key, option
):
    """A select filled by the fake with ``options[0][0]`` tests one option out of two.

    bilibili's 周排行榜 (``board='ranking'``) therefore never reached the executor
    anywhere in the fast tier: a dispatch that defaulting-rewrote the field, or read
    the field off the mode instead of the node, would have sent "(popular)"。 The
    measured fact is that the two boards are different questions from the site — one
    is 热门, one is 排行榜 — so losing the choice is losing the crawl.
    """
    mode = capabilities.mode_for(platform, mode_key)
    params = _params_for(platform, mode)
    params[field_key] = option
    node = {'id': 'node-1', 'type': 'source', 'title': '采集', 'params': params, 'platform': platform}

    rows = _source_plugin().execute_source_node(node, headless=True, ctx=None)

    assert rows, f'{platform}/{mode_key} produced nothing, so the argument below proves nothing'
    assert len(recorder) == 1, f'{platform}/{mode_key} reached {len(recorder)} crawler methods: {recorder}'
    called, kwargs = recorder[0]
    assert called == mode.handler, f'{platform}/{mode_key} must run {mode.handler}(), ran {called}()'
    assert field_key in kwargs, f'{platform}/{mode_key} lost {field_key} at the executor'
    assert kwargs[field_key] == option, (
        f'{platform}/{mode_key} sent {field_key}={kwargs[field_key]!r}, not the chosen {option!r}'
    )
    for key, value in capabilities.crawl_kwargs(mode, params).items():
        assert kwargs[key] == value, f'{platform}/{mode_key}: {key} arrived as {kwargs[key]!r}, not {value!r}'


# ─── A required field that arrives empty is a crawl nobody asked for ────


def _required_cases():
    """(platform, mode, field) for every required field of every crawler-mode."""
    out = []
    for cap in capabilities.CAPABILITIES:
        for mode in cap.modes:
            if mode.handler == 'comments':
                continue
            for field in mode.fields:
                if field.required:
                    out.append(
                        pytest.param(cap.platform, mode.key, field.key, id=f'{cap.platform}-{mode.key}-{field.key}')
                    )
    return out


@pytest.mark.parametrize('platform,mode_key,field_key', _required_cases())
def test_a_required_field_never_arrives_empty(app_module, recorder, platform, mode_key, field_key):
    """``required`` has to survive the trip, not just the panel.

    The fake handed every field whatever ``_SAMPLES`` happened to hold and nothing
    otherwise, so an author platform added to the matrix without a row there would
    have dispatched ``author=''`` — the same nothing a user gets told they may not
    submit — and every test here stayed green. ``mode_for``'s fallback makes that
    worse, not better: a node with no author still runs the author method. What is
    measured is therefore the value AT THE CRAWLER, and the pair list is derived from
    the matrix so the next required field is covered without an edit.
    """
    mode = capabilities.mode_for(platform, mode_key)
    params = _params_for(platform, mode)
    node = {'id': 'node-1', 'type': 'source', 'title': '采集', 'params': params, 'platform': platform}

    rows = _source_plugin().execute_source_node(node, headless=True, ctx=None)

    assert rows, f'{platform}/{mode_key} produced nothing, so the argument below proves nothing'
    assert len(recorder) == 1, f'{platform}/{mode_key} reached {len(recorder)} crawler methods: {recorder}'
    called, kwargs = recorder[0]
    assert called == mode.handler, f'{platform}/{mode_key} must run {mode.handler}(), ran {called}()'
    value = kwargs.get(field_key)
    assert value not in (None, '', [], {}), (
        f'{platform}/{mode_key} dispatched the required {field_key} as {value!r} — '
        'the sample table has no value for it, so nothing could have been crawled'
    )
    if isinstance(value, str):
        assert value.strip(), f'{platform}/{mode_key} dispatched {field_key} as blank whitespace'
    if field_key == 'author':
        assert 'keyword' not in kwargs, f'{platform}/{mode_key} also carried a keyword: {kwargs}'


# ─── The two ways a 热榜 mode differs from its own name ────────────────


def _hot_modes(with_board: bool):
    """Every ``hot`` mode, split by whether the site really offers a choice of board.

    Split from the declaration rather than from a hard-coded pair list, because the
    two halves below assert different things about the SAME partition: if a mode
    moved between them the counts here would say so before any dispatch assertion
    quietly stopped applying to it.
    """
    out = []
    for cap in capabilities.CAPABILITIES:
        for mode in cap.modes:
            if mode.handler != 'hot':
                continue
            if any(field.key == 'board' for field in mode.fields) is not with_board:
                continue
            out.append(pytest.param(cap.platform, mode.key, id=f'{cap.platform}-{mode.key}'))
    return out


def test_only_the_sites_that_publish_more_than_one_board_offer_the_choice():
    """``board`` is a choice, so it may exist only where the site has two answers.

    Measured: bilibili serves 热门 and 排行榜 out of one endpoint shape, and 红果短剧
    publishes four boards of one row shape, while zhihu's ``hot-lists/total``, weibo's
    ``ajax/side/hotSearch`` and douyin's ``hot/search/list`` each publish exactly one
    list. Offering a control that changes
    nothing is the harm — the handler would
    carry a parameter it cannot honour, and a node saved under the other value would
    look like it asked for something it never did. ``crawl_kwargs`` is the answer the
    crawler is actually called with, so that — not the field tuple — is what has to
    come back without the key.
    """
    hot_with_board = {
        (cap.platform, mode.key)
        for cap in capabilities.CAPABILITIES
        for mode in cap.modes
        if (mode.handler == 'hot' and any(field.key == 'board' for field in mode.fields))
    }
    hot_without_board = {
        (cap.platform, mode.key)
        for cap in capabilities.CAPABILITIES
        for mode in cap.modes
        if (mode.handler == 'hot' and not any(field.key == 'board' for field in mode.fields))
    }
    assert hot_with_board == {('bilibili', 'hot'), ('hongguo', 'hot')}, hot_with_board
    assert hot_without_board == {('weibo', 'hot'), ('zhihu', 'hot'), ('douyin', 'hot')}, hot_without_board
    # The whole grid: no mode besides these two carries a board, hot or otherwise,
    # so nothing else can smuggle one into a call.
    declaring = [
        f'{cap.platform}/{mode.key}'
        for cap in capabilities.CAPABILITIES
        for mode in cap.modes
        if any(field.key == 'board' for field in mode.fields)
    ]
    assert declaring == ['bilibili/hot', 'hongguo/hot'], declaring

    for platform, mode_key in sorted(hot_without_board):
        mode = capabilities.mode_for(platform, mode_key)
        kwargs = capabilities.crawl_kwargs(mode, capabilities.declared_defaults(platform))
        assert 'board' not in kwargs, f'{platform}/{mode_key} is called with a board it cannot honour: {kwargs}'
        assert kwargs, f'{platform}/{mode_key} declares no crawler argument at all'


@pytest.mark.parametrize('platform,mode_key', _hot_modes(with_board=False))
def test_a_board_the_site_never_offered_is_not_sent_even_from_a_stale_node(app_module, recorder, platform, mode_key):
    """The argument is not merely absent from the matrix — it must not leak in.

    A canvas saved while its node still carried ``board`` (an old file, or one copied
    from a bilibili source) must not hand weibo or zhihu a choice they never
    published. The dispatch test above only ever feeds the executor parameters the
    matrix declared, so without this case an implementation that echoed any stray
    ``params['board']`` straight into the call would have looked correct.
    """
    mode = capabilities.mode_for(platform, mode_key)
    params = _params_for(platform, mode)
    params['board'] = 'ranking'
    node = {'id': 'node-1', 'type': 'source', 'title': '热榜', 'params': params, 'platform': platform}

    rows = _source_plugin().execute_source_node(node, headless=True, ctx=None)

    assert rows, f'{platform}/{mode_key} produced nothing, so the argument list below proves nothing'
    assert len(recorder) == 1, f'{platform}/{mode_key} reached {len(recorder)} crawler methods: {recorder}'
    called, kwargs = recorder[0]
    assert called == mode.handler, f'{platform}/{mode_key} must run {mode.handler}(), ran {called}()'
    assert 'board' not in kwargs, f'{platform}/{mode_key} has no board to choose: {kwargs}'
    expected = capabilities.crawl_kwargs(mode, params)
    assert 'board' not in expected, f'the matrix itself declares a board for {platform}/{mode_key}'
    assert set(kwargs) - {'resume'} == set(expected), (
        f'{platform}/{mode_key} was called with '
        f'{sorted(set(kwargs) - set(expected) - {"resume"})} the matrix never declared, and lost '
        f'{sorted(set(expected) - set(kwargs))}'
    )


@pytest.mark.parametrize('platform,mode_key', _hot_modes(with_board=True))
def test_the_board_a_site_does_offer_reaches_the_crawler_as_a_value(app_module, recorder, platform, mode_key):
    """The other half of the partition: where a choice exists it is sent, as the
    site's own token rather than the panel's label.

    Pairing the two tests is what makes either failure visible. A dispatch that
    dropped ``board`` for every hot mode would pass the case above (nothing was sent,
    as promised) and fail here.
    """
    mode = capabilities.mode_for(platform, mode_key)
    params = _params_for(platform, mode)
    # The value is taken from the mode's own option list rather than typed in: the point is
    # that the matrix's value reaches the crawler, and a hardcoded token would quietly become
    # an off-list value the day a platform names its boards differently (红果's are 热播/
    # 真人/AI/漫剧). The last option is chosen because `_params_for` already fills option #0 —
    # so a crawler that never read `params['board']` would answer the default and fail here.
    board_field = next(field for field in mode.fields if field.key == 'board')
    chosen = board_field.options[-1][0]
    params['board'] = chosen
    node = {'id': 'node-1', 'type': 'source', 'title': '热榜', 'params': params, 'platform': platform}

    rows = _source_plugin().execute_source_node(node, headless=True, ctx=None)

    assert rows, f'{platform}/{mode_key} produced nothing, so the argument below proves nothing'
    assert len(recorder) == 1, f'{platform}/{mode_key} reached {len(recorder)} crawler methods: {recorder}'
    called, kwargs = recorder[0]
    assert called == mode.handler, f'{platform}/{mode_key} must run {mode.handler}(), ran {called}()'
    assert kwargs.get('board') == chosen, f'{platform}/{mode_key} sent board={kwargs.get("board")!r}'


def test_the_cookie_gate_is_asked_for_a_session_from_every_pair_but_four():
    """``needs_session`` decides what a canvas may run without a cookie, so it is
    answered pair by pair — never by "this platform is usually logged in".

    Measured: weibo's ``ajax/side/hotSearch`` gives the same board to an anonymous
    browser, while zhihu's ``hot-lists/total`` answers 401. The gate probes per
    PLATFORM, so one over-broad True refuses a board-only canvas for a cookie the
    site never wanted, and one over-broad False lets a crawl that does need a
    session start without one. This walks the whole grid and reports its size, so a
    newly exempt pair is a decision someone has to make out loud.
    """
    pairs = [(cap.platform, mode.key) for cap in capabilities.CAPABILITIES for mode in cap.modes]
    anonymous = [(platform, key) for platform, key in pairs if not capabilities.needs_session(platform, key)]
    # Four exemptions, each for a measured reason: weibo's board answers an anonymous
    # browser, wechat has no session to have at all (it has never been a cookie platform),
    # 红果短剧's four boards are served to a fresh browser on a platform with no login_url,
    # and 红果短剧's comment harvest holds NO session of ours — the desktop player carries
    # its own login (measured 2026-10-19), so a cookie question here could only be answered
    # "no" about a file this tool never reads or writes.
    exempt = {('weibo', 'hot'), ('wechat', 'posts'), ('hongguo', 'hot'), ('hongguo', 'comments')}
    assert {tuple(p) for p in anonymous} == exempt, f'of {len(pairs)} pairs these asked for no session: {anonymous}'
    for platform, key in pairs:
        if (platform, key) in exempt:
            continue
        assert capabilities.needs_session(platform, key) is True, f'{platform}/{key} quietly stopped needing a cookie'


def _crawler_pairs():
    """(platform, mode key) for every crawler-backed (non-comments) mode.

    A ``comments`` mode is out of scope here by construction, not by a skip: it is answered by the
    comment engine, which now honours the run's 无头 choice verbatim just like the source node — the
    old scrolled-panel window forcing was measured unnecessary and removed (pinned in
    ``test_workflow_api.py``'s ``TestACommentNodeHonoursHeadless``). There is no longer a
    ``never_headless`` or ``needs_window`` split to key on — #148 gave a headless Chrome a desktop
    fingerprint and measured every platform serving rows headless, so both executors honour the
    run's choice for all of them. This list is the whole grid that claim covers.
    """
    out = []
    for cap in capabilities.CAPABILITIES:
        for mode in cap.modes:
            if mode.handler == 'comments':
                continue
            out.append(pytest.param(cap.platform, mode.key, id=f'{cap.platform}-{mode.key}'))
    return out


@pytest.fixture
def browser_asked(app_module, recorder, monkeypatch):
    """The recorder again, keeping the arguments the executor handed to ``get_crawler``.

    ``recorder`` throws those away because the tests above only ask which method ran, and
    this test is about exactly one of them: whether the browser was asked to be headless.
    Layered on top of ``recorder`` rather than replacing it, because that fixture owns the
    ``running`` flag restore.
    """
    seen = {}

    def _make(platform, headless=True, **kwargs):
        seen['platform'] = platform
        seen['headless'] = headless
        seen['account'] = kwargs.get('account')
        return _RecordingCrawler()

    monkeypatch.setattr(app_module, 'get_crawler', _make)
    monkeypatch.setattr(_comment_plugin(), 'get_crawler', _make)
    return seen


@pytest.mark.parametrize('platform,mode_key', _crawler_pairs())
def test_every_crawler_mode_is_built_headless_exactly_as_asked(app_module, browser_asked, platform, mode_key):
    """#148: a headless source run stays headless on every platform, douyin and X included.

    Each of these pairs used to be forced into a visible window by a captcha class or a
    per-mode ``needs_window``; both are gone now that headless carries a desktop
    fingerprint. So the executor must build every one with ``headless=True`` when asked —
    a window bought on a guess is exactly what this asserts cannot happen.
    """
    mode = capabilities.mode_for(platform, mode_key)
    node = {
        'id': 'node-1',
        'type': 'source',
        'title': '采集',
        'params': _params_for(platform, mode),
        'platform': platform,
    }

    rows = _source_plugin().execute_source_node(node, headless=True, ctx=None)

    assert rows, f'{platform}/{mode_key} produced nothing, so the flag below proves nothing'
    assert browser_asked['headless'] is True, f'{platform}/{mode_key} opened a window nobody asked for'


def test_the_account_on_the_node_selects_the_browser(app_module, browser_asked):
    """Multi-account at the one seam that matters: the executor reads 账号 off the
    node and hands it to ``get_crawler``, so the crawl runs as that login's cookie and
    that account's profile — while the CRAWL METHOD never sees the parameter (it is
    ``_NOT_ARGS``-excluded, which the kwargs-equality tests above hold honest)."""
    mode = capabilities.mode_for('zhihu', 'posts')
    params = _params_for('zhihu', mode)
    params['account'] = 'work'
    node = {'id': 'node-1', 'type': 'source', 'title': '采集', 'params': params, 'platform': 'zhihu'}
    rows = _source_plugin().execute_source_node(node, headless=True, ctx=None)
    assert rows
    assert browser_asked['account'] == 'work'
    # and the crawl method itself was NOT given the account
    assert 'account' not in capabilities.crawl_kwargs(mode, params)


# ─── Feed: an upstream table column becomes the link list ───────────────


def _patch_harness(monkeypatch, seen, fail_url=None):
    """The browserless seam: 红果短剧's comment crawl runs no Selenium at all — the
    executor builds ``crawler_class(kind).browserless_comment_harness(...)`` instead of
    a session. The fake records through the SAME ``seen`` list so every comments test
    below asserts both doors identically."""
    import crawlers.platforms.hongguo.crawler as hongguo_module

    class _Harness:
        driver = None
        risk_blocked = False
        login_wall = False
        end_reason = None
        target_total = 0
        walk_counts = {}

        def __init__(self, params=None, log=None, abort=None):
            self.params = params or {}

        def walk(self, platform, url, limit):
            seen.append((platform, url, limit))
            if fail_url == url:
                raise RuntimeError('wall at the fed article')
            return [{'评论ID': f'c-{url}', '评论内容': '很好', '文章URL': url}], 'ok'

        def close(self):
            pass

    monkeypatch.setattr(
        hongguo_module.HongguoCrawler,
        'browserless_comment_harness',
        staticmethod(_Harness),
    )


def _patch_session(monkeypatch, seen, fail_url=None):
    """The comment engine's adapter seam: record (platform, url, limit) per link.

    ``fail_url`` raises once — which is how the resume test below leaves a real
    stored cursor behind instead of pretending one exists.
    """
    import crawlers.commenting.session as comments_module

    class _Session:
        def __init__(self, driver, log=None, **kwargs):
            self._log = log

        def walk(self, platform, url, limit):
            seen.append((platform, url, limit))
            if fail_url == url:
                raise RuntimeError('wall at the fed article')
            return [{'评论ID': f'c-{url}', '评论内容': '很好', '文章URL': url}], 'ok'

    monkeypatch.setattr(comments_module, 'CommentSession', _Session)
    _patch_harness(monkeypatch, seen, fail_url=fail_url)


def _comments_feed_node(platform, column='链接'):
    mode = capabilities.mode_for(platform, 'comments')
    params = _params_for(platform, mode)
    params['input_column'] = column
    return {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': platform}


@pytest.mark.parametrize('platform,mode_key', _pairs(handlers={'comments'}))
def test_a_fed_column_replaces_the_pasted_links(app_module, recorder, monkeypatch, platform, mode_key):
    """The feed is a REPLACEMENT, not an addition: the textarea the user overrode by
    naming a column must never crawl — merging would double-pay an article present in
    both lists and make the positional url_index cursor unrebuildable on 继续."""
    seen = []
    _patch_session(monkeypatch, seen)
    u1 = _SAMPLES[('urls', platform)]
    node = _comments_feed_node(platform)
    node['params']['urls'] = u1 + '-pasted'
    rows_out = _source_plugin().execute_source_node(
        node,
        headless=True,
        ctx=None,
        upstream=[('node-0', [{'链接': u1}, {'链接': u1 + '1'}])],
    )
    crawled = [url for _a, url, _l in seen]
    assert crawled == [u1, u1 + '1'], f'{platform}: fed column did not drive the crawl: {crawled}'
    assert all('-pasted' not in url for url in crawled), f'{platform} still crawled the pasted box'
    assert len(rows_out) == 2, f'{platform}: rows must come back downstream, got {rows_out}'


def test_the_fed_column_hands_the_crawler_its_list_in_order_with_blanks_and_dups(app_module, recorder, monkeypatch):
    """Row order, blanks skipped (counted, not guessed), first-occurrence dedupe.

    The dedupe leg is the resume contract: the comment engine counts links BY POSITION,
    so a duplicate cell would consume a cursor slot and buy the same article twice.
    """
    from i18n import t

    seen = []
    _patch_session(monkeypatch, seen)
    logs = []
    monkeypatch.setattr(app_module, 'add_log', logs.append)
    monkeypatch.setattr(_comment_plugin(), 'add_log', logs.append)
    u1 = _SAMPLES[('urls', 'zhihu')]
    u2 = u1 + '2'
    node = _comments_feed_node('zhihu')
    node['params']['urls'] = ''
    parent = [{'链接': u1}, {'链接': None}, {'链接': u1}, {'链接': '  '}, {}, {'链接': u2}]
    _source_plugin().execute_source_node(node, headless=True, ctx=None, upstream=[('node-0', parent)])
    assert [url for _a, url, _l in seen] == [u1, u2]
    assert t('source.feed_skipped', n=3) in logs, f'the skipped cells must be said, not silenced: {logs}'


def test_a_missing_fed_column_fails_by_name_not_with_an_empty_table(app_module, recorder, monkeypatch):
    seen = []
    _patch_session(monkeypatch, seen)
    node = _comments_feed_node('zhihu', column='不存在的列')
    node['params']['urls'] = ''
    u1 = _SAMPLES[('urls', 'zhihu')]
    with pytest.raises(ValueError) as exc:
        _source_plugin().execute_source_node(node, headless=True, ctx=None, upstream=[('n0', [{'链接': u1}])])
    assert '不存在的列' in str(exc.value), exc.value
    assert seen == [], 'a refused feed must not crawl anything'


def test_an_all_blank_feed_refuses_rather_than_crawling_nothing(app_module, recorder, monkeypatch):
    seen = []
    _patch_session(monkeypatch, seen)
    node = _comments_feed_node('zhihu')
    node['params']['urls'] = ''
    with pytest.raises(ValueError) as exc:
        _source_plugin().execute_source_node(
            node, headless=True, ctx=None, upstream=[('n0', [{'链接': None}, {'链接': ''}])]
        )
    assert seen == [], exc.value


def test_a_name_wire_alone_is_not_a_feed(app_module, recorder, monkeypatch):
    """``name → source`` is the labelling pattern this canvas has always had.

    A name node produces [] — an empty list is not a table. If "any input" meant
    "a feed", every labelled workflow would suddenly read a column that is not
    there and stop crawling its pasted links.
    """
    seen = []
    _patch_session(monkeypatch, seen)
    u1 = _SAMPLES[('urls', 'zhihu')]
    node = _comments_feed_node('zhihu')
    node['params']['urls'] = u1
    _source_plugin().execute_source_node(node, headless=True, ctx=None, upstream=[('name-1', [])])
    assert [url for _a, url, _l in seen] == [u1], 'the pasted box still rules when the only wire is a name label'


def test_a_fed_wechat_column_reaches_the_article_reader(app_module, recorder):
    """The non-comment half of the feed: wechat's reader takes the LIST itself."""
    mode = capabilities.mode_for('wechat', 'posts')
    params = _params_for('wechat', mode)
    params['input_column'] = '链接'
    params['urls'] = ''
    node = {'id': 'node-1', 'type': 'source', 'title': '文章', 'params': params, 'platform': 'wechat'}
    u1 = _SAMPLES[('urls', 'wechat')]
    rows = _source_plugin().execute_source_node(
        node, headless=True, ctx=None, upstream=[('node-0', [{'链接': u1}, {'链接': u1 + '2'}])]
    )
    assert rows
    called, kwargs = recorder[0]
    assert called == 'search'
    assert kwargs['urls'] == [u1, u1 + '2'], f'the fed column must be the crawler argument: {kwargs["urls"]}'
    assert 'input_column' not in kwargs, "the column name is the executor's, not the crawler's"


def test_a_fed_resume_rebuilds_the_list_and_crawls_only_the_missing_one(app_module, recorder, monkeypatch, tmp_path):
    """The whole point of feeding: 继续 pays only for the articles the wall refused.

    A real RunStore sits under this because the thing under test is the hand-off —
    the list the second attempt rebuilds from the parent rows must be POSITIONALLY
    identical to the first one's, or the stored ``url_index`` skips the wrong link.
    """
    from services.runs.store import RunStore

    u1 = _SAMPLES[('urls', 'zhihu')]
    u2 = u1 + '1'
    store = RunStore(str(tmp_path / 'feed-resume.db'))
    store.start_run('r-feed', 'feedwf', 'fp-canvas', headless=True)
    store.begin_node('r-feed', 'node-1', 'source', title='评论', fingerprint='fp-node')
    parent = [{'链接': u1}, {'链接': u2}]

    seen = []
    _patch_session(monkeypatch, seen, fail_url=u2)
    node = _comments_feed_node('zhihu')
    node['params']['urls'] = ''
    ctx = {'store': store, 'run_id': 'r-feed', 'fingerprints': {'node-1': 'fp-node'}, 'skipped_seen': {}}
    with pytest.raises(RuntimeError):
        _source_plugin().execute_source_node(node, headless=True, ctx=ctx, upstream=[('node-0', parent)])
    assert [url for _a, url, _l in seen] == [u1, u2], 'the first attempt must have reached the wall'
    cursor = store.get_cursor('r-feed', 'node-1')
    assert cursor.get('url_index') == 1, f'the interrupted attempt must leave its position: {cursor}'

    # The wall is gone, the rows already paid are still stored, and the parent
    # table is the same — the resume must crawl u2 ONLY.
    seen2 = []
    _patch_session(monkeypatch, seen2)
    rows = _source_plugin().execute_source_node(
        node, headless=True, ctx=dict(ctx, resume=True), upstream=[('node-0', parent)]
    )
    assert [url for _a, url, _l in seen2] == [u2], f'继续 re-paid for a settled article: {seen2}'
    assert len(rows) == 2, f'the resumed table must carry BOTH articles, got {rows}'


def test_a_comment_node_that_raises_still_publishes_its_part_files(app_module, recorder, monkeypatch, tmp_path):
    """A failed comment node still owes the user the shards it already wrote (M4).

    The executor merged its PartWriters AFTER the ``try/finally``, so anything that escaped the
    walk — a refused adapter, a harness that would not start, a locked runs.db in the sink — lost
    the merged file too, and with “保留分片” off those shards were never individually recorded,
    so 智能清除-by-record could not find them: orphaned files in the export folder. The source
    crawl closes the same hole by merging in every handler; the comment path must too."""
    from services.runs.store import RunStore

    u1 = _SAMPLES[('urls', 'zhihu')]
    u2 = u1 + '9'
    store = RunStore(str(tmp_path / 'raise-merge.db'))
    store.start_run('r-raise', 'raisewf', 'fp-canvas', headless=True)
    store.begin_node('r-raise', 'node-1', 'source', title='评论', fingerprint='fp-raise')

    export = tmp_path / 'exports'
    export.mkdir()
    monkeypatch.setattr(app_module.Config, 'EXPORT_DIR', str(export))

    seen = []
    _patch_session(monkeypatch, seen, fail_url=u2)
    node = _comments_feed_node('zhihu')
    node['params']['urls'] = f'{u1}\n{u2}'
    node['params']['keep_parts'] = False  # merged-only: the ONLY file is the one finish() writes
    node['params']['format'] = 'json'
    ctx = {'store': store, 'run_id': 'r-raise', 'fingerprints': {'node-1': 'fp-raise'}, 'skipped_seen': {}}

    with pytest.raises(RuntimeError):
        _comment_plugin().execute_comment_node(node, headless=True, ctx=ctx)
    written = sorted(p.name for p in export.glob('*'))
    assert written, 'the walk raised after u1 landed, yet no merged file was published (orphaned rows)'
    body = '\n'.join(p.read_text(encoding='utf-8') for p in export.glob('*'))
    assert u1 in body, f'the merged file must carry the link that did succeed: {written}'


def test_a_repeated_comment_run_names_the_ledger_skip(app_module, recorder, monkeypatch, tmp_path):
    """A comment node that files 0 rows because the ledger owns every comment must SAY so.

    The source-crawl path already prints ``run.dedupe_skipped`` / ``..._all_skipped`` on a re-run (the
    ``_execute_source_node`` tail reads ``ctx['skipped_seen'][nid]``). The comment path has the SAME ledger
    (``_source_stream``'s row_sink refuses an item_key it already owns) but printed only “共 0 条评论” —
    a silent zero that reads exactly like a thread with no comments. Measured live 2026-09-29 on YouTube:
    the second run of one video's comments filed nothing and named nothing. Two runs against one store,
    the same comment id: the first pass must file it, the second must grow both narration lines.
    """
    from i18n import t
    from services.runs.store import RunStore

    u1 = _SAMPLES[('urls', 'zhihu')]
    mode = capabilities.mode_for('zhihu', 'comments')
    params = _params_for('zhihu', mode)
    params['urls'] = u1
    # ``input_column`` stays empty: this is the pasted-URL shape, not a fed one.
    node = {'id': 'node-1', 'type': 'source', 'title': '评论', 'params': params, 'platform': 'zhihu'}

    store = RunStore(str(tmp_path / 'comment-dedupe.db'))
    store.start_run('r-cc', 'ccwf', 'fp-cc', headless=True)
    store.begin_node('r-cc', 'node-1', 'source', title='评论', fingerprint='fp-node')
    ctx = {'store': store, 'run_id': 'r-cc', 'fingerprints': {'node-1': 'fp-node'}, 'skipped_seen': {}}

    seen: list = []
    _patch_session(monkeypatch, seen)
    logs: list = []
    monkeypatch.setattr(app_module, 'add_log', logs.append)
    monkeypatch.setattr(_comment_plugin(), 'add_log', logs.append)

    first = _source_plugin().execute_source_node(node, headless=True, ctx=ctx)
    assert len(first) == 1, f'the first pass must file the comment before a repeat means anything: {first}'
    assert seen, 'the comment engine was never reached, so nothing was actually deduped'
    # A first run files everything it read; nothing was skipped, so the narration stays silent.
    assert t('run.dedupe_skipped', n=1) not in logs, f'a first run named a ledger skip it did not pay: {logs}'
    assert t('run.dedupe_all_skipped') not in logs, logs

    logs.clear()
    again = _source_plugin().execute_source_node(node, headless=True, ctx=ctx)
    assert again == [], f'the repeat re-filed a comment the ledger already owns: {again}'
    assert t('run.dedupe_skipped', n=1) in logs, f'a re-run that skipped 1 named nothing: {logs}'
    assert t('run.dedupe_all_skipped') in logs, (
        f'a re-run whose whole thread was ledger-owned must say the row budget is empty and what to do next: {logs}'
    )
