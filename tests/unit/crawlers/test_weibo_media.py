"""weibo's 类型 cell: what the payload's attachment block says, and what the text says.

The search card and the author endpoint share one vocabulary (``类型``), and the author
endpoint's payload carries the attachment block — ``page_info`` — so 视频 is read from the
site's own word for it, never inferred from a caption. Emoji arrive in two forms here: the
bracketed spelling the site prints in text (``[可怜]``) and a rendered emoji picture the
caller sees in the DOM.
"""

import json

import pytest

import crawlers.core.crawler as base_module
from crawlers.platforms.weibo import rows

pytestmark = pytest.mark.unit


class TestVideoIn:
    def test_a_video_attachment_block_says_video(self):
        assert rows.video_in({'page_info': {'type': 'video', 'object_type': 'video'}}) is True
        assert rows.video_in({'page_info': {'object_type': 'video'}}) is True

    def test_another_attachment_is_not_a_video(self):
        assert rows.video_in({'page_info': {'type': 'article'}}) is False
        assert rows.video_in({'page_info': {'type': 'music'}}) is False

    def test_no_attachment_block_is_not_a_video(self):
        assert rows.video_in({}) is False
        assert rows.video_in({'page_info': None}) is False
        assert rows.video_in(None) is False


class TestPostKind:
    def test_a_caption_beside_a_picture_is_both(self):
        assert rows.post_kind(text='三亚攻略', images=2, video=False) == '文本 | 图片'

    def test_a_video_with_a_caption_keeps_its_text_marker(self):
        assert rows.post_kind(text='海边的日落', images=0, video=True) == '文本 | 视频'

    def test_the_dom_emoji_answer_adds_the_marker(self):
        assert rows.post_kind(text='今天很开心', images=0, video=False, emoji=True) == '文本 | 表情'

    def test_an_emoji_only_caption_is_not_text(self):
        assert rows.post_kind(text='[可怜]', images=0, video=False) == '表情'

    def test_a_picture_only_post_is_image_alone(self):
        assert rows.post_kind(text='', images=1, video=False) == '图片'


class TestThePostPayload:
    """``statuses/show`` is shaped by the same function the author timeline uses."""

    SHOW = {
        'id': '4900000000000001',
        'mid': '4900000000000001',
        'user': {'id': '6302837173', 'screen_name': '某人'},
        'created_at': 'Wed Sep 24 15:42:51 +0800 2026',
        'text_raw': '三亚攻略 [可怜]',
        'source': 'iPhone客户端',
        'pic_num': 2,
        'page_info': {'type': 'video'},
        'reposts_count': 3,
        'comments_count': 4,
        'attitudes_count': 5,
        'topic_struct': [{'topic_url': 'https://s.weibo.com/weibo?q=%23三亚%23', 'title': ''}],
    }

    def test_a_pasted_post_carries_the_search_modes_columns(self):
        row = rows.post_row(self.SHOW)
        assert row['发布者'] == '某人' and row['正文'] == '三亚攻略 [可怜]'
        assert row['用户链接'] == 'https://weibo.com/u/6302837173', 'a pasted post names its own author'
        assert row['链接'] == 'https://weibo.com/detail/4900000000000001'
        assert row['话题'] == '三亚'
        assert row['图片链接'] == '', 'the payload carries pic_ids only, never picture URLs'
        assert row['类型'] == '文本 | 表情 | 图片 | 视频'
        assert row['视频数'] == 1

    def test_the_author_walk_still_files_the_page_it_addressed(self):
        row = rows.post_row(self.SHOW, '6302837173')
        assert row['用户链接'] == 'https://weibo.com/u/6302837173'

    def test_every_link_shape_names_its_post(self):
        assert rows.weibo_bid('https://weibo.com/detail/4900000000000001') == '4900000000000001'
        assert rows.weibo_bid('https://weibo.com/1/RhYNar0R1') == 'RhYNar0R1'
        assert rows.weibo_bid('https://weibo.com/u/6302837173') == ''
        assert rows.show_url('4900000000000001') == 'https://weibo.com/ajax/statuses/show?id=4900000000000001'

    def test_a_dead_link_is_an_empty_answer_not_a_refusal(self):
        answer = {'status': 200, 'body': '{"ok": 0, "message": "does not exist"}', 'error': ''}
        assert rows.detail_row(answer, 'https://weibo.com/') == (None, '')

    def test_an_html_answer_with_a_login_page_is_the_session_being_refused(self):
        answer = {'status': 200, 'body': '<html><title>扫码登录</title>手机号登录 请先登录</html>', 'error': ''}
        assert rows.detail_row(answer, 'https://passport.weibo.com/sso/signin') == (None, 'login')

    def test_a_risk_page_is_named_as_risk_not_as_a_cookie_problem(self):
        answer = {'status': 200, 'body': '<html>当前请求存在异常，请稍后再试</html>', 'error': ''}
        assert rows.detail_row(answer, 'https://weibo.com/') == (None, 'blocked')


class TestGetDetail:
    """The crawler's one attachment point: park on weibo.com, ask the endpoint, shape the answer."""

    def _crawler(self, monkeypatch, answer, current='https://weibo.com/'):
        import crawlers.platforms.weibo.crawler as weibo_crawler
        from crawlers.core.crawler import Crawler
        from crawlers.platforms.weibo.crawler import WeiboCrawler

        class Driver:
            current_url = current

            def get(self, url):
                self.current_url = url

        driver = Driver()
        monkeypatch.setattr(Crawler, '_create_driver', lambda self, *a, **k: setattr(self, 'driver', driver))
        monkeypatch.setattr(base_module.time, 'sleep', lambda s: None)
        monkeypatch.setattr(weibo_crawler.pagefetch, 'fetch', lambda *_a, **_k: answer)
        return WeiboCrawler(headless=True), driver

    def test_one_pasted_link_is_one_post_row(self, monkeypatch):
        answer = {'status': 200, 'body': json.dumps(TestThePostPayload.SHOW, ensure_ascii=False), 'error': ''}
        crawler, _driver = self._crawler(monkeypatch, answer)
        row = crawler.get_detail('https://weibo.com/detail/4900000000000001')
        assert row and row['正文'] == '三亚攻略 [可怜]' and row['微博ID'] == '4900000000000001'
        assert crawler.login_wall is False

    def test_an_empty_answer_files_nothing_and_does_not_accuse_the_session(self, monkeypatch):
        crawler, _driver = self._crawler(monkeypatch, {'status': 200, 'body': '{"ok": 0}', 'error': ''})
        assert crawler.get_detail('https://weibo.com/detail/4900000000000001') is None
        assert crawler.login_wall is False and crawler.risk_blocked is False

    def test_a_login_html_answer_latches_the_wall_so_the_walk_stops(self, monkeypatch):
        body = '<html><title>扫码登录</title>手机号登录 请先登录</html>'
        crawler, _driver = self._crawler(monkeypatch, {'status': 200, 'body': body, 'error': ''})
        crawler.login_url = 'https://passport.weibo.com/sso/signin'
        crawler.driver.current_url = 'https://passport.weibo.com/sso/signin'
        assert crawler.get_detail('https://weibo.com/detail/4900000000000001') is None
        assert crawler.login_wall is True
