"""WeChat's body ceiling: a small knob that was previously hardcoded in the middle of a scraper.

WeChat cut every article at a literal 5000 characters with a ``'...'`` suffix. Long posts lost
their ending, and nothing downstream could tell a truncated body from a short one that simply
ended there — which is exactly what feeds a keyword/sentiment analysis a quietly wrong input.
"""

import pytest
from core.config import Config

from crawlers.platforms.wechat.crawler import WechatCrawler

pytestmark = pytest.mark.unit


class TestWechatBodyCeiling:
    def test_a_short_body_is_returned_untouched(self, monkeypatch):
        monkeypatch.setattr(Config, 'WECHAT_BODY_MAX_CHARS', 100)
        assert WechatCrawler._clip('三亚的海很蓝') == '三亚的海很蓝'

    def test_a_long_body_is_cut_and_marked(self, monkeypatch):
        """The marker is the whole point: without it a cut body is
        indistinguishable from an article that ended there."""
        monkeypatch.setattr(Config, 'WECHAT_BODY_MAX_CHARS', 10)
        clipped = WechatCrawler._clip('一' * 30)
        assert clipped == '一' * 10 + '…'
        assert len(clipped) == 11

    def test_zero_means_keep_everything(self, monkeypatch):
        long_text = '句' * 50000
        monkeypatch.setattr(Config, 'WECHAT_BODY_MAX_CHARS', 0)
        assert WechatCrawler._clip(long_text) == long_text
        monkeypatch.setattr(Config, 'WECHAT_BODY_MAX_CHARS', None)
        assert WechatCrawler._clip(long_text) == long_text, 'a missing config must not truncate'

    def test_the_ceiling_is_configurable_not_hardcoded(self):
        assert hasattr(Config, 'WECHAT_BODY_MAX_CHARS'), 'the knob must live in Config'
        original = Config.WECHAT_BODY_MAX_CHARS
        Config.WECHAT_BODY_MAX_CHARS = 12345
        try:
            assert len(WechatCrawler._clip('字' * 20000)) == 12346
        finally:
            Config.WECHAT_BODY_MAX_CHARS = original

    def test_an_empty_body_stays_empty(self, monkeypatch):
        monkeypatch.setattr(Config, 'WECHAT_BODY_MAX_CHARS', 10)
        assert WechatCrawler._clip('') == ''
        assert WechatCrawler._clip(None) == ''
