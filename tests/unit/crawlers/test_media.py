"""The one vocabulary behind a 类型 cell, measured on the four shapes a post has.

The column belongs to the crawl contract, not to a platform: 小红书 and 微博 must
spell the same post the same way, and the order must be fixed or a value filter
stops matching. These cases pin the composition and the two emoji forms the
platforms actually print (a unicode character and a bracketed name).
"""

import pytest

from crawlers.engine import media

pytestmark = pytest.mark.unit


class TestKinds:
    def test_the_order_is_fixed_and_the_join_is_the_shared_separator(self):
        cell = media.kinds(text=True, emoji=True, images=True, video=True)
        assert cell == '文本 | 表情 | 图片 | 视频'

    def test_only_the_markers_the_post_carries_are_written(self):
        assert media.kinds(text=True, images=True) == '文本 | 图片'
        assert media.kinds(video=True) == '视频'
        assert media.kinds() == ''

    def test_a_picture_note_with_a_caption_is_not_a_text_only_post(self):
        assert media.kinds(text=True, images=True) == '文本 | 图片'


class TestEmoji:
    @pytest.mark.parametrize('body', ['👍', '👍🏽', '1️⃣', '❤️', '🏳️‍🌈'])
    def test_a_unicode_emoji_is_an_emoji(self, body):
        assert media.emoji_in(body) is True
        assert media.words_in(body) is False, 'an all-emoji caption is not 文本'

    @pytest.mark.parametrize('body', ['[完啦R]', '[可怜]'])
    def test_the_bracketed_site_form_is_an_emoji(self, body):
        assert media.emoji_in(body) is True
        assert media.words_in(body) is False

    def test_a_word_beside_an_emoji_is_still_text(self):
        assert media.words_in('好[完啦R]') is True
        assert media.words_in('不错 👍') is True

    def test_a_bracketed_number_is_a_reference_not_an_emoji(self):
        assert media.emoji_in('[1]') is False
        assert media.words_in('[1]') is True

    def test_whitespace_and_punctuation_only_is_not_text(self):
        assert media.words_in(' \n ') is False

    def test_a_sentence_that_merely_mentions_brackets_keeps_its_words(self):
        assert media.words_in('【注】见正文') is True
        assert media.emoji_in('【注】见正文') is False
