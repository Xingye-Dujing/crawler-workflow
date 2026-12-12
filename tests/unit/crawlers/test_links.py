"""帖子正文's shared walk: one page per pasted link, in order, resumable at the first hole.

The loop used to live in 小红书's crawler and had to be copied for every platform that wanted the
mode. It is one function now (``crawlers/core/links.py``), and these cases pin the four facts that
must not vary per platform: the links are opened in the order given, a dead one costs its row and
not the walk, the cursor records only a POSITION, and a session the site refuses stops the walk
instead of spending one navigation per remaining link.
"""

import pytest

import crawlers.core.crawler as base_module
from crawlers.core.crawler import Crawler
from crawlers.core.faults import CrawlerStopped
from crawlers.platforms.xiaohongshu.crawler import XiaohongshuCrawler as Xhs
from i18n import t

pytestmark = pytest.mark.unit

LINKS = [f'https://www.xiaohongshu.com/explore/{mark * 18}' for mark in ('a', 'b', 'c')]


class _Driver:
    """No page is ever read here: every case stubs ``get_detail`` (the crawl's one platform hook)."""


@pytest.fixture
def make_crawler(monkeypatch):
    monkeypatch.setattr(base_module.time, 'sleep', lambda s: None)

    def _make():
        driver = _Driver()

        def fake_create(self, *args, **kwargs):
            self.driver = driver

        monkeypatch.setattr(Crawler, '_create_driver', fake_create)
        return Xhs(headless=True)

    return _make


def _read_all(crawler):
    """A reader that answers one row per link, named after it."""

    def read(url):
        return {'链接': url, '标题': 't'}

    crawler.get_detail = read


class TestOnePagePerLink:
    def test_the_links_are_opened_in_the_order_given(self, make_crawler):
        crawler = make_crawler()
        opened = []
        crawler.get_detail = lambda url: opened.append(url) or {'链接': url}
        rows = crawler.posts_body(urls=LINKS)
        assert opened == LINKS
        assert [row['链接'] for row in rows] == LINKS

    def test_blank_lines_are_not_links(self, make_crawler):
        crawler = make_crawler()
        _read_all(crawler)
        rows = crawler.posts_body(urls=['', '  ', LINKS[0], '\n'])
        assert len(rows) == 1

    def test_the_cursor_is_a_position_and_never_the_link_list(self, make_crawler):
        crawler = make_crawler()
        _read_all(crawler)
        crawler.posts_body(urls=LINKS[:2])
        position = crawler.position
        assert position['url_total'] == 2 and position['url_index'] == 2 and position['done'] == 2
        assert not any(isinstance(value, (list, tuple, set)) for value in position.values()), position

    def test_a_finished_walk_leaves_nothing_unread(self, make_crawler):
        crawler = make_crawler()
        _read_all(crawler)
        crawler.posts_body(urls=LINKS)
        assert crawler.links_left == 0


class TestADeadLinkIsNotTheEnd:
    def test_the_row_is_lost_the_link_is_named_and_the_walk_continues(self, make_crawler, caplog):
        crawler = make_crawler()
        crawler.get_detail = lambda url: None if url == LINKS[0] else {'链接': url}
        rows = crawler.posts_body(urls=LINKS)
        assert [row['链接'] for row in rows] == LINKS[1:], 'a dead first link must not cost the rest'
        assert t('crawl.postBody.empty', url=LINKS[0]) in ' '.join(caplog.text.splitlines())

    def test_the_cursor_stops_at_the_first_hole_while_done_keeps_counting(self, make_crawler):
        crawler = make_crawler()
        crawler.get_detail = lambda url: None if url == LINKS[0] else {'链接': url}
        crawler.posts_body(urls=LINKS)
        assert crawler.position['url_index'] == 0, '继续 must re-enter the link that answered nothing'
        assert crawler.position['done'] == 2

    def test_an_exception_costs_one_row_and_says_so(self, make_crawler, caplog):
        crawler = make_crawler()

        def read(url):
            if url == LINKS[1]:
                raise RuntimeError('boom')
            return {'链接': url}

        crawler.get_detail = read
        rows = crawler.posts_body(urls=LINKS)
        assert [row['链接'] for row in rows] == [LINKS[0], LINKS[2]]
        assert t('crawl.postBody.error', err='boom') in caplog.text

    def test_a_stop_is_re_raised_instead_of_becoming_an_empty_link(self, make_crawler):
        crawler = make_crawler()

        def read(_url):
            raise CrawlerStopped(t('crawl.stopped'))

        crawler.get_detail = read
        with pytest.raises(CrawlerStopped):
            crawler.posts_body(urls=LINKS)


class TestAResumedWalkReplaysFromItsHole:
    def test_a_proven_prefix_is_not_fetched_again(self, make_crawler):
        crawler = make_crawler()
        opened = []
        crawler.get_detail = lambda url: opened.append(url) or {'链接': url}
        crawler.posts_body(urls=LINKS, resume={'url_total': 3, 'url_index': 1, 'done': 1})
        assert opened == LINKS[1:]

    def test_the_cursor_of_a_resume_starts_where_it_was_left(self, make_crawler):
        crawler = make_crawler()
        _read_all(crawler)
        crawler.posts_body(urls=LINKS, resume={'url_total': 3, 'url_index': 1, 'done': 1})
        assert crawler.position['url_total'] == 3


class TestARefusedSessionStopsTheWalk:
    def test_a_latched_wall_stops_instead_of_opening_the_rest(self, make_crawler):
        crawler = make_crawler()
        opened = []

        def read(url):
            opened.append(url)
            if url == LINKS[1]:
                crawler.login_wall = True
            return {'链接': url}

        crawler.get_detail = read
        rows = crawler.posts_body(urls=LINKS)
        assert opened == LINKS[:2], 'a dead session must not be spent on every remaining link'
        assert len(rows) == 2
        assert crawler.links_left == 1, 'the executor reads this to settle the node as refused, not short'

    def test_a_latched_risk_page_stops_the_walk_too(self, make_crawler):
        crawler = make_crawler()
        opened = []

        def read(url):
            opened.append(url)
            crawler.risk_blocked = url == LINKS[0]
            return {'链接': url}

        crawler.get_detail = read
        crawler.posts_body(urls=LINKS)
        assert opened == LINKS[:1]


class TestTheModeIsTheSameOnEveryPlatform:
    """The matrix side of the same promise: one factory, four declarations, one handler."""

    @pytest.mark.parametrize('platform', ['zhihu', 'weibo', 'douyin', 'xiaohongshu'])
    def test_each_platform_declares_the_shared_mode(self, platform):
        from capabilities.registry import feed_of, link_fields, mode_for, required_missing

        from crawlers import crawler_class

        mode = mode_for(platform, 'posts_body')
        assert mode is not None, f'{platform} lost 帖子正文'
        assert mode.handler == 'posts_body' and mode.collects == 'page_per_row'
        assert callable(getattr(crawler_class(platform), 'posts_body', None))
        assert [f.key for f in required_missing(mode, {})] == ['urls']
        assert [f.key for f in link_fields(mode)] == ['urls']
        assert [f.key for f, _column in feed_of(mode)] == ['urls']
        assert link_fields(mode)[0].links_of == platform

    def test_the_label_is_the_one_the_panel_already_shows(self):
        from capabilities.registry import mode_for

        assert mode_for('weibo', 'posts_body').label_key == 'settings.collectPostBody'
