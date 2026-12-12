"""weibo's 类型 cell: what the payload's attachment block says, and what the text says.

The search card and the author endpoint share one vocabulary (``类型``), and the author
endpoint's payload carries the attachment block — ``page_info`` — so 视频 is read from the
site's own word for it, never inferred from a caption. Emoji arrive in two forms here: the
bracketed spelling the site prints in text (``[可怜]``) and a rendered emoji picture the
caller sees in the DOM.
"""

import pytest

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
