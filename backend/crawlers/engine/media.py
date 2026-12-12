"""What one post carries, in the one vocabulary behind a 类型 column.

A platform answers its own facts — how many pictures it saw, whether the page
rendered a video, whether its emoji are characters or the bracketed names the site
prints — and this module only composes those facts into the cell. 小红书 and 微博
therefore spell the same post shape the same way, and a later platform reuses the
vocabulary instead of inventing a second one.

The markers are additive because a post is rarely one thing: a caption beside
three pictures is ``图片 | 文本``, and a video with a caption and an emoji is
``文本 | 表情 | 视频``. ``文本`` means words remain once the emoji are taken out —
an emoji-only post is ``表情`` alone, not a text post with a picture.
"""

import re

TEXT = '文本'
EMOJI = '表情'
IMAGE = '图片'
VIDEO = '视频'
#: The separator 话题/图片链接 already use. One fixed order, because a column whose
#: markers reorder per row cannot be filtered or counted by value.
JOIN = ' | '

#: Unicode emoji as characters: faces, pictographs, transport, flags, keycaps,
#: skin tones, variation selectors and the zero-width joiner that binds a family.
_EMOJI = re.compile(
    '['
    '\U0001f000-\U0001faff'  # pictographs, emoticons, transport, supplemental
    '\u2600-\u27bf'  # misc symbols and dingbats (⭐ ✅ ❤ ...)
    '\u2b00-\u2bff'  # arrows/stars that carry an emoji presentation
    '\ufe0f\ufe0e\u200d'  # variation selectors 15/16 and the zero-width joiner
    '\u20e3'  # keycap combining mark
    ']'
)

#: The bracketed emoji spelling the Chinese platforms print in their own text:
#: weibo's ``text_raw`` carries ``[可怜]`` (measured on comments) and 小红书's
#: note/comment text carries ``[完啦R]`` (measured 2026-12-12). A bracketed number
#: is a reference, not an emoji, so it is deliberately left out.
EMOJI_TOKEN = re.compile(r'\[(?!\d+\])[^\[\]\s]{1,12}\]')

#: A keycap emoji is an ASCII base plus its combining mark (``1️⃣`` is ``1`` +
#: U+FE0F + U+20E3), so the base digit would otherwise be read as a word.
_KEYCAP = re.compile('[0-9#*]\ufe0f?\u20e3')


def emoji_in(text: str) -> bool:
    """Whether *text* carries an emoji, as a character or in the site's bracket form."""
    raw = str(text or '')
    return bool(_EMOJI.search(raw) or EMOJI_TOKEN.search(raw))


def words_in(text: str) -> bool:
    """Whether *text* carries anything besides emoji.

    The question a ``文本`` marker asks: an all-emoji post is not text, while a
    caption that merely ends in ``[完啦R]`` is. Whitespace is not a word.
    """
    return bool(EMOJI_TOKEN.sub('', _EMOJI.sub('', _KEYCAP.sub('', str(text or '')))).strip())


def kinds(*, text: bool = False, emoji: bool = False, images: bool = False, video: bool = False) -> str:
    """The 类型 cell: the markers the post carries, in one fixed order."""
    marks = (TEXT if text else '', EMOJI if emoji else '', IMAGE if images else '', VIDEO if video else '')
    return JOIN.join(mark for mark in marks if mark)
