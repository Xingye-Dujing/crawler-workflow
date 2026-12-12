"""知乎's 帖子正文: one pasted answer/article link, read into the search mode's own columns.

A pasted link is the search card with the page itself as its source. What the card prints as a
"作者名：" prefix, the page publishes as data (the first content item's ``data-zop``), so both modes
go through the same readers and a canvas can chain 搜索 and 帖子正文 without a second table shape.
A bare question link is refused by name — one question holds many answers.
"""

import logging

import pytest
from selenium.common.exceptions import NoSuchElementException

import crawlers.core.crawler as base_module
from crawlers.core.crawler import Crawler
from crawlers.platforms.zhihu.crawler import ZhihuCrawler
from i18n import t

pytestmark = pytest.mark.unit

ANSWER = 'https://www.zhihu.com/question/504996154/answer/2076100000'
ARTICLE = 'https://zhuanlan.zhihu.com/p/789'


class El:
    """One node: its text, its attributes, and the child selectors it can answer."""

    def __init__(self, text='', attrs=None, children=None):
        self.text = text
        self.attrs = dict(attrs or {})
        self.children = dict(children or {})

    def get_attribute(self, name):
        return self.attrs.get(name, '')

    def find_element(self, _by, selector):
        if selector in self.children:
            return self.children[selector]
        raise NoSuchElementException(selector)

    def find_elements(self, _by, selector):
        found = self.children.get(selector)
        if found is None:
            return []
        return found if isinstance(found, list) else [found]


class Driver:
    """A page that answers the selectors the crawler's own readers ask for, and nothing else."""

    def __init__(self, page):
        self.page = page
        self.current_url = ''
        self.visited = []

    def get(self, url):
        self.visited.append(url)
        self.current_url = url

    def find_element(self, by, selector):
        return self.page.find_element(by, selector)

    def find_elements(self, by, selector):
        return self.page.find_elements(by, selector)

    def execute_script(self, _script, *args):
        return getattr(args[0], 'text', '') if args else ''

    def set_script_timeout(self, _seconds):
        pass


def _answer_page(zop='{"authorName": "数据里的作者", "type": "answer", "itemId": "2"}'):
    """One answer page: the question's title, the answer's body, counters and its own payload."""
    body = El('这是一个回答的正文，没有“作者名：”前缀。')
    item = El(
        attrs={'data-zop': zop, 'data-za-detail-view-path-module': 'AnswerItem'},
        children={
            '.RichContent-inner .RichText': body,
            '.ContentItem-title a': El('如何评价这件事？', {'href': ANSWER}),
            '.VoteButton': El('赞同 1.2 万'),
            '.ContentItem-actions button, .ContentItem-actions a': [El('123 条评论')],
            '.ContentItem-time a': El('发布于 2022年01月24日 10:00'),
            '.ContentItem-time a, .ContentItem-time div': El('发布于 2022年01月24日 10:00'),
        },
    )
    return El(
        children={
            '.AnswerItem, .ContentItem': item,
            '.ContentItem-title, .QuestionHeader-title': El('如何评价这件事？'),
            '.QuestionHeader-title': El('如何评价这件事？'),
            '.AuthorInfo-name': El('页面上的作者'),
        }
    )


@pytest.fixture
def make_crawler(monkeypatch):
    monkeypatch.setattr(base_module.time, 'sleep', lambda s: None)

    def _make(page):
        driver = Driver(page)

        def fake_create(self, *args, **kwargs):
            self.driver = driver

        monkeypatch.setattr(Crawler, '_create_driver', fake_create)
        return ZhihuCrawler(headless=True), driver

    return _make


class TestOnePastPost:
    def test_an_answer_link_answers_the_search_modes_columns(self, make_crawler):
        crawler, driver = make_crawler(_answer_page())
        row = crawler.get_detail(ANSWER)
        assert driver.visited == [ANSWER], 'the pasted link is the page that is opened'
        assert row['标题'] == '如何评价这件事？'
        assert row['正文'].startswith('这是一个回答的正文')
        assert row['赞同数'] == 12000 and row['评论数'] == 123
        assert row['发布时间'] == '2022-01-24 10:00'
        assert row['作者'] == '数据里的作者', (
            "the page's own data names the author; the card's prefix rule does not apply"
        )
        assert row['分类'] == '回答'
        assert row['链接'] == ANSWER

    def test_the_author_falls_back_to_the_visible_markup(self, make_crawler):
        crawler, _driver = make_crawler(_answer_page(zop=''))
        row = crawler.get_detail(ANSWER)
        assert row['作者'] == '页面上的作者'

    def test_a_question_link_is_refused_by_name_and_costs_no_navigation(self, make_crawler, caplog):
        """One question holds many answers: filing its first as "the post" would be a wrong row."""
        caplog.set_level(logging.INFO)
        crawler, driver = make_crawler(_answer_page())
        assert crawler.get_detail('https://www.zhihu.com/question/504996154') is None
        assert driver.visited == []
        assert t('crawl.zhihu.linkNotPost', url='https://www.zhihu.com/question/504996154') in caplog.text

    def test_an_article_link_is_a_post_too(self, make_crawler):
        crawler, driver = make_crawler(_answer_page(zop='{"type": "article", "itemId": "789"}'))
        row = crawler.get_detail(ARTICLE)
        assert driver.visited == [ARTICLE]
        assert row['链接'] == ARTICLE and row['正文']
