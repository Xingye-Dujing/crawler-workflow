"""Weibo's value-shaping rules: what an address, a timestamp, a card's HTML and a board entry mean.

Separated from the walk because every rule here was measured on a *value* rather than on an
interaction: which digit shapes actually address a person, that the endpoint and the search page
stamp the same column in two different formats, that a topic's name is not in the field named
``title``. Those claims are about data, and they used to be reachable only by instantiating a
crawler.

One honest limit on that claim: :func:`hot_row` uses ``as_index``, which lives with the crawl
contract in :mod:`crawlers.core.crawler` (it is the cursor-field coercion every platform's resume
path shares). So importing this module loads that module — what it does NOT need is a driver, a
selector or a site.
"""

import json
import re
from datetime import timedelta
from urllib.parse import quote, unquote

from crawlers.core.crawler import as_index
from crawlers.engine import media, times
from crawlers.engine.counters import parse_count
from crawlers.engine.wall import looks_blocked, looks_like_login_page

# The author walk addresses a person by their numeric uid only; the mymblog endpoint
# honours `uid`, and a screen name addresses nobody (measured).
_UID_PATTERNS = (
    re.compile(r'(?:^|\.)weibo\.com/u/(\d{5,})'),
    re.compile(r'(?:^|//)m?\.?weibo\.(?:com|cn)/u/(\d{5,})'),
    re.compile(r'weibo\.com/(\d{5,})(?:[/?#]|$)'),
    re.compile(r'^(\d{5,})$'),
)


def weibo_uid(value: str) -> str:
    """Digits, a ``weibo.com/u/<uid>`` profile link, a ``weibo.com/<uid>/<post>`` link
    or the search row's own 用户链接 → the numeric uid.

    Anything without one of those digit shapes is refused with ``''``: opening a
    guessed profile would report "this person posted nothing" about a page that is
    not theirs, which is worse than saying the address was not a uid. The ``/u/<id>``
    form is matched only on a weibo host (a taobao ``/u/123456`` is a different
    person), and query/fragment junk is stripped first because the real 用户链接
    carries ``?refer_flag=…``.
    """
    raw = str(value or '').strip().split('#')[0].split('?')[0]
    if not raw:
        return ''
    for pattern in _UID_PATTERNS:
        match = pattern.search(raw)
        if match:
            return match.group(1)
    return ''


def hot_row(item: dict, rank: int) -> dict | None:
    """One board entry, flattened. ``word`` is the topic; ``word_scheme`` carries
    the ``#…#`` form the site publishes. ``note`` duplicates ``word`` on the
    measured rows, so it is not a column of its own."""
    word = str(item.get('word') or '').strip()
    if not word:
        return None
    scheme = str(item.get('word_scheme') or '').strip() or word
    heat = item.get('num')
    return {
        '排名': as_index(item.get('realpos'), rank),
        '标题': word,
        '话题': scheme,
        '热度': as_index(heat, 0) if str(heat or '').strip() else parse_count(str(item.get('label') or '')),
        '链接': f'https://s.weibo.com/weibo?q={quote(scheme)}',
    }


def video_in(raw: dict) -> bool:
    """Whether the payload's own attachment block says this post is a video.

    ``page_info`` names the attachment, and a video post says ``video`` under
    ``type`` or ``object_type`` — the same pair CatBus' weibo normalizer reads.
    Anything else (an article card, a music card, no block at all) is not a video,
    so 视频 is never inferred from a caption.
    """
    info = (raw or {}).get('page_info')
    if not isinstance(info, dict):
        return False
    named = {str(info.get('type') or '').strip().lower(), str(info.get('object_type') or '').strip().lower()}
    return 'video' in named


def post_kind(*, text: str, images: int, video: bool, emoji: bool = False) -> str:
    """One post's 类型 cell, in the shared 文本/表情/图片/视频 vocabulary.

    ``emoji`` is the platform's DOM answer for a rendered emoji picture; the two
    text forms (a unicode character and the site's ``[完啦R]`` token) are read from
    *text* itself. A pure-emoji post is 表情 alone because ``words_in`` removes both.
    """
    return media.kinds(
        text=media.words_in(text),
        emoji=emoji or media.emoji_in(text),
        images=images > 0,
        video=video,
    )


def _int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def post_row(raw: dict, uid: str = '') -> dict | None:
    """Flatten one status payload into the SEARCH mode's column set.

    Both walks that read a status as JSON use it: the author timeline (``mymblog``) and 帖子正文
    (``statuses/show``). Same keys as the search card on purpose: author, keyword and link crawls of
    one platform feed the same cleaning/analysis nodes, and a table that differs per mode is the
    "same video, two tables" trap. ``uid`` is the author a timeline walk ADDRESSED (whose page the
    row belongs to); a pasted link names its own post instead, so 用户链接 comes from the payload's
    user. The counters are already ints here, so they are NOT run through :func:`parse_count` (which
    reads the search page's 万-labelled text). Columns the payload cannot fill honestly — 图片链接
    (only ``pic_ids``, no URLs), 话题 beyond ``topic_struct`` — are left empty rather than guessed;
    视频数 and 类型's 视频 marker DO read the payload's own ``page_info`` (see :func:`video_in`), so a
    video post is not filed as a text post.
    """
    user = (raw or {}).get('user') or {}
    mid = str(raw.get('mid') or raw.get('id') or '')
    if not mid:
        return None
    text = str(raw.get('text_raw') or '') or strip_html(str(raw.get('text') or ''))
    pictures = _int(raw.get('pic_num'))
    video = video_in(raw)
    owner = str(uid or user.get('id') or '')
    return {
        '发布者': str(user.get('screen_name') or ''),
        '发布时间': normalise_time(raw.get('created_at')),
        '发布来源': str(raw.get('source') or ''),
        '正文': text,
        '类型': post_kind(text=text, images=pictures, video=video),
        '转发数': _int(raw.get('reposts_count')),
        '评论数': _int(raw.get('comments_count')),
        '点赞数': _int(raw.get('attitudes_count')),
        '图片链接': '',
        '图片数': pictures,
        '话题': author_topics(raw.get('topic_struct')),
        '视频数': 1 if video else 0,
        '用户链接': f'https://weibo.com/u/{owner}' if owner else '',
        '链接': f'https://weibo.com/detail/{mid}',
        '微博ID': mid,
    }


def weibo_bid(url: str) -> str:
    """Extract the weibo id — /detail/<mid> or weibo.com/<uid>/<bid>. A profile is not a post."""
    text = str(url or '')
    if re.search(r'weibo\.com/u/\d+', text):
        # `/u/<uid>` is a person's page. Reading it as a post id would ask the status endpoint for a
        # user and file the refusal as "this link answered nothing" — the same address is a valid
        # answer to 某作者的作品, and a wrong one to 帖子正文/评论.
        return ''
    m = re.search(r'/detail/(\d+)', text)
    if m:
        return m.group(1)
    m = re.search(r'weibo\.com(?:/.*)?/([A-Za-z0-9]{6,})', text)
    return m.group(1) if m else ''


def show_url(bid: str) -> str:
    """One post's own payload, fetched in-page: the answer the comment walk already reads."""
    return f'https://weibo.com/ajax/statuses/show?id={bid}'


def mymblog_url(uid: str, page: int) -> str:
    """One page of an account's timeline (the author walk's cursor rides in the address)."""
    return f'https://weibo.com/ajax/statuses/mymblog?uid={uid}&page={page}&feature=0'


def hourly_urls(keyword: str, start, end) -> list:
    """The search windows a date range becomes: one address per hour, end exclusive.

    Built from the two dates by ``timedelta`` — never by the clock — so a resume REBUILDS the same
    list instead of carrying it in the cursor.
    """
    encoded = quote(keyword)
    urls = []
    cur = start
    while cur < end:
        nxt = min(cur + timedelta(hours=1), end)
        ss = cur.strftime('%Y-%m-%d-%H')
        es = nxt.strftime('%Y-%m-%d-%H')
        urls.append(f'https://s.weibo.com/weibo?q={encoded}&typeall=1&suball=1&timescope=custom%3A{ss}%3A{es}&Refer=g')
        cur = nxt
    return urls


def detail_row(answer: dict, parked: str = '') -> tuple[dict | None, str]:
    """(row, refusal) for one ``statuses/show`` answer — see :meth:`WeiboCrawler.get_detail`.

    The endpoint answers JSON only while the session is alive: a dead one is served the passport or
    risk page as HTML. That is why the body is judged before it is parsed — the comment walk draws
    the same line, and a link that merely cannot be read must not be reported as a dead cookie.
    """
    body = str((answer or {}).get('body') or '')
    try:
        payload = json.loads(body)
    except ValueError:
        payload = None
    row = post_row(payload) if isinstance(payload, dict) else None
    if row:
        return row, ''
    if looks_like_login_page(parked, body):
        return None, 'login'
    if looks_blocked(body, url=parked):
        return None, 'blocked'
    return None, ''


def normalise_time(value) -> str:
    # The endpoint stamps 'Wed Sep 24 15:42:51 +0800 2026'; the search page shows the
    # site's own wording instead — an absolute Chinese date for old posts and a relative
    # label ("3小时前") for recent ones. Two shapes in one column is the documented defect,
    # so both are resolved to one readable absolute form here rather than shipping an
    # English stamp beside a Chinese label beside a relative word. The comment engine
    # parses the same stamp, so the formats live in engine/times.py — a second copy here
    # is what the helper exists to prevent.
    return times.absolute(value)


def strip_html(text: str) -> str:
    return re.sub(r'<[^>]+>', '', text).strip()


def author_topics(struct) -> str:
    # topic_struct carries {topic_url, title} with an EMPTY title; the name lives
    # url-encoded between %23…%23 (#…#) in topic_url's q= parameter.
    names = []
    for item in struct or []:
        url = str((item or {}).get('topic_url') or '')
        match = re.search(r'q=([^&]+)', url)
        if not match:
            continue
        label = unquote(match.group(1)).strip('#').strip()
        if label and label not in names:
            names.append(label)
    return ' | '.join(names)


def page_url(base_url: str) -> str:
    cleaned = re.sub(r'[?&]page=\d+', '', base_url)
    return f'{cleaned}{"&" if "?" in cleaned else "?"}page='
