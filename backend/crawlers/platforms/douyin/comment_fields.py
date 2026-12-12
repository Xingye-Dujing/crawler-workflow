"""What one rendered douyin comment SAYS — the field rules, the 类型 cells and the row builder.

Separated from :mod:`crawlers.platforms.douyin.comments` (which drives the panel) for the same reason
``rows.py`` was separated from the post crawler: every rule here is a statement about a *value*, and a
value rule can be tested without a browser.

Two layouts feed it, both measured: a video page prints each comment's text line by line, while the
gallery page (``/note/<id>``, where a 图文 id redirects) prints author, body, a “作者回复过” chip, the
date and the counters as sibling blocks whose ``innerText`` has no newlines. Fields are therefore
classified by SHAPE in both readers, and a truncated preview (the site's bare “...” marker) never
becomes 评论内容.
"""

import re

from crawlers.engine import media, times
from crawlers.engine.counters import parse_count

# ``1周前·江苏`` / ``刚刚`` / ``2026-08-04`` — douyin puts the relative time and
# the IP 地区 in one line, and it is the only line of the block that is neither a
# name, the text itself, nor a number.
WHEN_RE = re.compile(r'^(?:刚刚|\d+\s*(?:分钟|小时|天|周|月|年)前|\d{4}-\d{1,2}-\d{1,2})(?:·.+)?$')
SUBS_RE = re.compile(r'展开\s*(\d+)\s*条回复')
#: The site's preview ellipsis: a comment too long for the panel ends its visible part with a bare
#: “...” block (measured 2026-12-13 on the gallery page, where it is a block of its own). It is a
#: truncation MARK, not something the person wrote, so it never becomes 评论内容.
ELLIPSIS_RE = re.compile(r'[.…]{2,}')
#: A cell that is nothing but a count: ``12`` / ``1.2万`` / ``1.2w`` / ``3,204`` / ``99+``.
#: Anchored on purpose — a comment that merely mentions a number is not its like count.
BARE_COUNT_RE = re.compile(r'^\s*\d[\d,.]*\s*(?:万|亿|[wWkK])?\+?\s*$')


def fields_of_text(text: str) -> tuple:
    """One rendered comment's innerText → (author, content, when, region, likes, subs).

    The panel's line order is fixed but not dense: an author whose name is empty
    collapses a line, so the fields are recognised by *shape* (a date-shaped line,
    a bare number, a 展开N条回复 label) rather than by index.

    The time line is the anchor, not just another field. The text used to be
    ``lines[1]`` unconditionally, which filed ``1天前·北京`` as the comment when the
    author line had absorbed it — a row whose 评论内容 is a timestamp is a lie in the
    column the user reads — and it dropped every line after the first on a comment
    that wraps, so a two-line comment lost its second line (“不漏采” is the whole
    point of this table). Lines between the author and the anchor are therefore the
    text, joined; a number standing there is part of what someone wrote, not the
    like count, which only ever sits below the anchor.
    """
    lines = [line.strip() for line in str(text or '').split('\n') if line.strip() and line.strip() != '...']
    author = lines[0] if lines else ''
    when, region, likes, subs = '', '', 0, 0
    anchor = next((i for i, one in enumerate(lines[1:], 1) if WHEN_RE.match(one)), None)
    head = lines[1:anchor] if anchor is not None else lines[1:2]
    content = '\n'.join(head)
    tail_start = (anchor + 1) if anchor is not None else 2
    for line in lines[tail_start:]:
        match = SUBS_RE.search(line)
        if match and not subs:
            subs = int(match.group(1))
            continue
        # A like count is not always bare digits: past 10k the panel renders 1.2万 / 1.2w.
        # ``isdigit()`` rejected those and the line was then ignored entirely, so the most
        # liked comments — the ones a summary leans on — were filed as 0 likes.
        if not likes and BARE_COUNT_RE.match(line):
            likes = parse_count(line)
    if anchor is not None:
        when, _, region = lines[anchor].partition('·')
        when, region = when.strip(), region.strip()
    return author, content, when, region, likes, subs


def fields_of_blocks(blocks) -> tuple:
    """One rendered comment from its leaf text blocks: (author, content, when, region, likes, subs, emoji).

    Blocks are what both layouts share. The user link owns 作者, a ``1天前·江苏``-shaped block owns
    时间/地区, “展开N条回复” owns 子回复数, the first bare count after the date owns 点赞数, the site's
    own chip is dropped, and everything between the author and the date is the comment. ``emoji`` is an
    inline image inside one of those body blocks; pictures are read separately by the panel script.
    """
    author = ''
    when, region = '', ''
    likes = subs = 0
    emoji = False
    body = []
    dated = False
    for block in blocks or []:
        if not isinstance(block, dict):
            continue
        text = str(block.get('text') or '').strip()
        if not text or ELLIPSIS_RE.fullmatch(text):
            continue
        if not author and block.get('author'):
            author = text
            continue
        if not dated and WHEN_RE.match(text):
            when, _, region = text.partition('·')
            when, region = when.strip(), region.strip()
            dated = True
            continue
        match = SUBS_RE.search(text)
        if match and not subs:
            subs = int(match.group(1))
            continue
        if dated:
            # Everything below the date is the counters row (digit counts, 分享, 回复): only the first
            # bare count is a figure, the rest are controls with no number to publish.
            if not likes and BARE_COUNT_RE.match(text):
                likes = parse_count(text)
            continue
        if block.get('tag'):
            continue
        body.append(text)
        if block.get('imgs'):
            emoji = True
    return author, '\n'.join(body), when, region, likes, subs, emoji


def read_comment(one) -> tuple:
    """(author, content, when, region, likes, subs, media) for one panel reading.

    ``blocks`` is the rendered DOM (both layouts); a probe or an older fixture carries only the
    line-broken text under ``own`` (a reply reading names it ``text``), which the original splitter
    still reads.
    """
    reading = one if isinstance(one, dict) else {}
    blocks = reading.get('blocks')
    if blocks:
        author, content, when, region, likes, subs, emoji = fields_of_blocks(blocks)
    else:
        author, content, when, region, likes, subs = fields_of_text(reading.get('own') or reading.get('text'))
        emoji = False
    return (
        author,
        content,
        when,
        region,
        likes,
        subs,
        {
            'pictures': [str(src) for src in (reading.get('pictures') or []) if str(src).strip()],
            'emoji': emoji,
            'video': bool(reading.get('video')),
        },
    )


def media_of(reading) -> dict:
    """The 类型/图片链接 facts one reading carries, with the empty answer for a probe/old fixture."""
    raw = reading.get('media') if isinstance(reading, dict) else None
    if not isinstance(raw, dict):
        return {'pictures': [], 'emoji': False, 'video': False}
    return {
        'pictures': [str(src) for src in (raw.get('pictures') or []) if str(src).strip()],
        'emoji': bool(raw.get('emoji')),
        'video': bool(raw.get('video')),
    }


def merge_media(into: dict, reading) -> None:
    """Fold a re-read's media in: a picture mounts late, and the same item is read every round it shows."""
    fresh = media_of(reading)
    for src in fresh['pictures']:
        if src not in into['pictures']:
            into['pictures'].append(src)
    into['emoji'] = into['emoji'] or fresh['emoji']
    into['video'] = into['video'] or fresh['video']


def _kind_cells(content: str, reading) -> dict:
    """类型 and 图片链接 for one comment, in the same vocabulary the post tables use."""
    facts = media_of(reading)
    return {
        '类型': media.kinds(
            text=media.words_in(content),
            emoji=facts['emoji'] or media.emoji_in(content),
            images=bool(facts['pictures']),
            video=facts['video'],
        ),
        '图片链接': media.JOIN.join(facts['pictures']),
    }


def exact_declared(reported) -> bool:
    """Whether the site's own counter is an EXACT figure rather than a rounded label.

    douyin prints ``3388`` on small threads and ``3.4万`` / ``99+`` on large ones. A shortfall
    against an exact denominator is a hole in the walk; against a rounded one it may simply be
    the rounding, and pinning the cursor there would make 继续 replay a link that was already
    complete.
    """
    text = str(reported or '').strip()
    if not BARE_COUNT_RE.match(text) or re.search(r'[万亿wWkK+]', text):
        return False
    return parse_count(text) > 0


def rows_of_threads(threads: dict, url: str) -> tuple:
    """Ordered parent→reply rows and the UNCOLLECTED reply count, numbered across the whole panel.

    ``threads`` is ``{parent_key: {author, content, when, region, likes, subs, replies: {key: {...}}}}``
    in first-seen order (``dict`` preserves it). 楼层 is a single continuous floor over parents and
    their replies (so a reply's 父楼层 can point back at its parent's number), exactly like zhihu's.

    A parent's **子回复数** is the number of reply rows we actually landed (the user's "实际子行数"),
    falling back to the site's declared “展开N条回复” when the thread could not be opened. ``nested`` is
    the sum of ``declared − captured`` over every parent — the replies the denominator counts but this
    walk never reached — so the ``comment.dyShort`` gap stays honest whether or not the threads opened,
    and reply rows (now real rows) are never double-counted against it.
    """
    rows = []
    nested = 0
    floor = 0
    for slot in threads.values():
        floor += 1
        parent_floor = floor
        captured = len(slot['replies'])
        nested += max(slot['subs'] - captured, 0)
        rows.append(
            {
                '平台': 'douyin',
                '文章URL': url,
                '评论ID': str(slot.get('cid') or ''),
                '评论者': slot['author'],
                '评论者主页': '',
                '评论内容': slot['content'],
                **_kind_cells(slot['content'], slot),
                # The panel prints a relative wording for anything recent ("1天前"), which
                # is the cell this module's own time matcher exists to find. Resolved at
                # the row boundary so every platform's 评论时间 is one format; the region
                # that shares the same line is split off before this and is unaffected.
                '评论时间': times.absolute(slot['when']),
                '评论地区': slot['region'],
                '点赞数': slot['likes'],
                '子回复数': captured if captured else slot['subs'],
                '楼层': parent_floor,
                '父楼层': '',
            }
        )
        for reply in slot['replies'].values():
            floor += 1
            rows.append(
                {
                    '平台': 'douyin',
                    '文章URL': url,
                    '评论ID': str(reply.get('cid') or ''),
                    '评论者': reply['author'],
                    '评论者主页': '',
                    '评论内容': reply['content'],
                    **_kind_cells(reply['content'], reply),
                    '评论时间': times.absolute(reply['when']),
                    '评论地区': reply['region'],
                    '点赞数': reply['likes'],
                    '子回复数': 0,
                    '楼层': floor,
                    '父楼层': parent_floor,
                }
            )
    return rows, nested
