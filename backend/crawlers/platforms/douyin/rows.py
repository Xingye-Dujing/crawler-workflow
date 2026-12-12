"""What douyin's published strings mean, and the rows they turn into — no browser, no page.

The crawler answers "how do I get this answer" (open, wait, scroll, click the overlay). This module
answers the other question, "what does this field say", and it is separable because every rule in it
was measured on a *value*, not on an interaction: which id shape addresses a creator, why a ``0`` on
the hot board is not the same statement as a blank, why a relative “3天前” may be filed from one cell
and refused from another.

Keeping it here is also what makes those rules testable without a driver —
``tests/integration/test_douyin_crawler.py`` exercises them as plain functions. A copy of this logic
inside a method would need a browser to be checked at all, and the refusals below are exactly the
kind that must not be discovered on a live crawl.
"""

import re
from urllib.parse import quote

from crawlers.core.video import _stamp
from crawlers.engine import media, times
from crawlers.engine.counters import has_count, parse_count

#: A post id, as it appears in ``/video/<id>``, ``/note/<id>`` (图文帖), ``?modal_id=<id>`` or a
#: pasted share link. Both routes name the same aweme; measured 2026-12-12, a 图文 post is linked as
#: ``/note/<id>`` while a search result opens it through ``…&modal_id=<id>``.
_POST_ID_RE = re.compile(r'/(?:video|note)/(\d{15,20})')
_MODAL_ID_RE = re.compile(r'[?&]modal_id=(\d{15,20})')

#: A full calendar date with a four-digit year: 2025年11月12日, 2026-08-04, 2026/8/4, 2026.8.4.
#: Anchored at the start of a segment so trailing tags/prose are not captured.
_DATE_RE = re.compile(r'^(\d{4}\s*[年./-]\s*\d{1,2}\s*[月./-]\s*\d{1,2}\s*日?)')

#: The gallery's own tag. Measured 2026-12-12 on a 图文 search result: a post's pictures are served
#: from ``douyinpic.com`` with ``biz_tag=aweme_images`` (``tplv-dy-aweme-images``), while a comment's
#: picture says ``aweme_comment`` — so the tag picks the post's pictures out of every ``<img>`` on a
#: page whose class names are build hashes, and the swiper mounting one URL twice is deduped away.
GALLERY_TAG = 'aweme_images'


def aweme_id(url: str) -> str:
    """The aweme id from a video link, a 图文 link, a search-result modal link or a bare id."""
    text = str(url or '').strip()
    if re.fullmatch(r'\d{15,20}', text):
        return text
    match = _POST_ID_RE.search(text) or _MODAL_ID_RE.search(text)
    return match.group(1) if match else ''


def overlay_link(aweme_id: str) -> str:
    """The feed page's own overlay link for one post id (``?modal_id=<id>``).

    Measured 2026-12-13 on the user's ``7712070414474166779``: opening ``/note/<id>`` renders the
    author and the gallery but **no counters, no caption and no publish date**, so the note page alone
    cannot name the post; the same id asked for through ``douyin.com/?modal_id=<id>`` lands on
    ``/jingxuan?modal_id=<id>`` with the post in the site's overlay and every field present (desc,
    点赞/收藏/评论/分享, ``@作者 · 11-5 · 图文``, and the gallery under ``biz_tag=aweme_images``).
    A video id asked this way opens the same overlay, so the link is safe for any post.
    """
    return f'https://www.douyin.com/?modal_id={aweme_id}'


def route_of(url: str) -> str:
    """Which page a link asks for: ``modal`` (a page carrying modal_id), ``note`` or ``video``.

    ``''`` means the link names no post this crawl can open. The distinction is load-bearing for
    帖子正文: a search-result link shows its post in the site's overlay (the only route measured to
    serve a 图文 gallery), while ``/note/`` and ``/video/`` are the post's own pages.
    """
    text = str(url or '').strip()
    if _MODAL_ID_RE.search(text):
        return 'modal'
    if re.search(r'/note/\d{15,20}', text):
        return 'note'
    return 'video' if _POST_ID_RE.search(text) or re.fullmatch(r'\d{15,20}', text) else ''


def gallery(urls) -> list:
    """The post's own pictures among a page's image URLs, in DOM order, one per picture."""
    pictures = []
    for src in urls or []:
        text = str(src or '').strip()
        if GALLERY_TAG in text and text not in pictures:
            pictures.append(text)
    return pictures


def _counter(value):
    """A counter's own label → its number; a label the page never printed → blank, never 0."""
    return parse_count(value) if has_count(value) else ''


#: The word the site prints in a post's own meta line for a gallery: ``@dlwlrma · 11-5 · 图文 …``.
#: Measured 2026-12-13 on a live 图文 post, and it is the one signal that survives both edges: a 图文
#: page (and its overlay) also mounts the site's ``<video>`` player block, while a video's cover art can
#: carry the same ``aweme_images`` URL tag (measured 2026-12-12). Neither of those alone says what the
#: post is; the site's own word does.
GALLERY_MARK = '图文'


def marked_gallery(facts: dict) -> bool:
    """Whether the post's own meta line calls it a 图文 post."""
    return GALLERY_MARK in str((facts or {}).get('info') or '')


def post_row(facts: dict, post_id: str) -> dict | None:
    """One post's row, from the facts both readers collect (the overlay and the page itself).

    The two readers hit the same ``data-e2e`` names, so the row is built once here. A 图文 post
    (``aweme_type=68`` on the site — a gallery of ``aweme_images``) gets 图片数/图片链接 and 类型's
    图片 marker. What decides "gallery" is the tagged pictures TOGETHER with the site's own 图文 word
    (:func:`marked_gallery`), because measured on 2026-12-13 a gallery's page mounts a ``<video>``
    block too, and a video's cover can carry the gallery tag — the meta line is the only answer that
    is about the post rather than about the page. Identity is the caption, its date or — for a
    gallery — its pictures: a page that printed none is not data.
    """
    text = str(facts.get('text') or '')
    publish = str(facts.get('publish') or '')
    pictures = gallery(facts.get('pictures'))
    if facts.get('video') and pictures and not marked_gallery(facts):
        # The player's own cover is not a picture the post published.
        pictures = []
    if not text and not publish and not pictures:
        return None
    # A gallery is published at /note/<id> and a video at /video/<id>; the two routes redirect into
    # each other, so naming the one this row's own content answers to keeps the link honest.
    route = 'note' if pictures else 'video'
    return {
        '标题': str(facts.get('title') or text)[:120],
        '正文': text,
        '作者': str(facts.get('author') or ''),
        '粉丝数': facts.get('followers') or '',
        '获赞数': facts.get('liked') or '',
        '发布时间': publish,
        '类型': media.kinds(
            text=media.words_in(text),
            emoji=media.emoji_in(text),
            images=bool(pictures),
            video=bool(facts.get('video')) and not pictures,
        ),
        '视频ID': str(post_id),
        '点赞数': _counter(facts.get('digg')),
        '评论数': _counter(facts.get('comment')),
        '收藏数': _counter(facts.get('collect')),
        '转发数': _counter(facts.get('share')),
        '图片数': len(pictures),
        '图片链接': ' | '.join(pictures),
        '链接': f'https://www.douyin.com/{route}/{post_id}',
    }


def sec_uid(value: str) -> str:
    """The ``sec_uid`` a profile link (or a pasted token) identifies.

    Douyin addresses a creator by this opaque token only — ``/user/<numeric uid>``
    is not a route on the web app — and the token is handed out on every video page
    as ``a[href*="/user/"]``, so a pasted profile link is the thing a user can
    actually bring here. A bare token is accepted on its shape (long, no spaces):
    a display name is what people try first and it addresses nobody, and opening a
    guessed profile would report "this account posted nothing" about a page that
    belongs to someone else.
    """
    text = str(value or '').strip()
    if not text:
        return ''
    from_link = re.search(r'/user/([A-Za-z0-9_.-]{10,})', text)
    if from_link:
        return from_link.group(1)
    return text if re.fullmatch(r'[A-Za-z0-9_.-]{30,}', text) else ''


def published(value):
    """The site's own figure, or blank when it published none.

    ``as_index`` would answer 0 for a missing value, and on this board 0 is a claim:
    the pinned top entry really is published as ``0`` at one hour and ``null`` at
    another (measured twice the same day), so only a blank says "the site gave no
    number here" without also saying it counted one.
    """
    return value if isinstance(value, int) and not isinstance(value, bool) else ''


def hot_row(item: dict, rank: int) -> dict | None:
    """One board entry, flattened by what the answer actually publishes.

    ``word`` is both the title and the topic on this site — weibo publishes a separate
    ``#…#`` form and douyin does not, so 话题 is not invented as a second column of the
    same text. ``position`` is the site's own rank and it is **absent** on the pinned
    entry, which is why the caller's index is only a fallback. The link is the address
    the board's own anchors use: ``/hot/<sentence_id>/<word>``, verified today against
    four DOM hrefs and the ids in the same answer.
    """
    word = str(item.get('word') or '').strip()
    sentence = str(item.get('sentence_id') or '').strip()
    if not word or not sentence:
        return None
    # ``published(...) or rank`` read a REAL 0 as "absent": ``published`` exists precisely because the
    # pinned top entry is published as ``0`` (see its docstring), and Python's ``or`` then replaced that
    # 0 with the caller's index — the row said #1 for the entry the site ranked 0. Only a blank falls
    # back to the index.
    board_rank = published(item.get('position'))
    return {
        '排名': rank if board_rank == '' else board_rank,
        '标题': word,
        '热度': published(item.get('hot_value')),
        '观看数': published(item.get('view_count')),
        '视频数': published(item.get('video_count')),
        '讨论视频数': published(item.get('discuss_video_count')),
        '发布时间': _stamp(item.get('event_time')),
        '链接': f'https://www.douyin.com/hot/{sentence}/{quote(word)}',
    }


def clean_publish(value) -> str:
    """“发布时间：2026-08-04 16:32” → “2026-08-04 16:32”, and a relative word resolved.

    This cell is labelled 发布时间 by the page itself, so its content IS a time — including
    the relative wording it uses for a very recent video, which ``times.absolute`` turns into
    a date. Not to be confused with :func:`publish_from_info`, whose ``·``-split segment is not
    a dedicated time node and therefore keeps refusing relative words: there we cannot be sure
    the token is a time at all.
    """
    text = str(value or '')
    stripped = text.split('：')[-1].strip() if '：' in text else text.strip()
    return times.absolute(stripped)


def publish_from_info(info: str) -> str:
    """The publish date out of ``video-info`` (``@作者 · 2025年11月12日 #标签…``) — or blank.

    The overlay has no dedicated publish-time node and its date is coarser than the standalone
    page. This accepts ONLY a year-bearing calendar date at the start of a segment; a hashtag
    (``#2025年高考``), a relative word (``刚刚``/``3天前``) or a year-less fragment (``2月25日``)
    is left out rather than filed as a timestamp — a half-token that sorts as a date is exactly
    the "right column name, wrong value" the repo refuses elsewhere.
    """
    for part in str(info or '').split('·'):
        token = part.strip()
        if token.startswith('#'):
            continue
        match = _DATE_RE.match(token)
        if match:
            return re.sub(r'\s+', '', match.group(1))[:40]
    return ''


def author_from_related(related: str) -> tuple:
    """Pull the author block out of the related-videos panel.

    It is the only place the web player names the author with its follower
    count, and the line is unpunctuated (``泫九粉丝167.0万获赞1157.5万关注``), so
    the split is on the two labels rather than on positions that shift with the
    episode list.
    """
    match = re.search(r'^(.*?)粉丝([\d.]+[万千]?)获赞([\d.]+[万千]?)', related.strip())
    if not match:
        return '', 0, 0
    return match.group(1).strip(), parse_count(match.group(2)), parse_count(match.group(3))
