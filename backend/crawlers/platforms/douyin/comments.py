"""douyin comments: the panel walk — mount, read, expand, scroll.

What a rendered comment SAYS (fields, 类型/图片链接 cells, rows) lives in
:mod:`crawlers.platforms.douyin.comment_fields`, and the page-side scripts in
:mod:`crawlers.platforms.douyin.comment_panel`.
"""

import contextlib

from selenium.common.exceptions import JavascriptException
from selenium.webdriver.common.action_chains import ActionChains

from crawlers.commenting.protocol import BLOCKED, DEAD, OK
from crawlers.commenting.walks import register, replies_wanted
from crawlers.engine import feed, pacing
from crawlers.engine.counters import parse_count
from crawlers.engine.wall import looks_blocked
from crawlers.platforms.douyin.comment_fields import exact_declared, merge_media, read_comment, rows_of_threads
from crawlers.platforms.douyin.comment_panel import (
    EXPAND_RE,
    FIND_TAB_JS,
    MARK_JS,
    POPUP_CLOSE_JS,
    THREADS_JS,
    UNTRIED_JS,
)
from crawlers.platforms.douyin.rows import aweme_id, overlay_link, route_of
from i18n import stop_reason_label, t

#: The field rules, the 类型 cells and the row builder live in
#: :mod:`crawlers.platforms.douyin.comment_fields` — every rule there is a statement about a value and
#: is tested without a browser. This module drives the panel: mount, read, expand, scroll.

#: douyin's comment walk runs its page-side scripts out of
#: :mod:`crawlers.platforms.douyin.comment_panel` — the panel read (``THREADS_JS``), the once-only
#: expander marks and the popup closer.


@register('douyin')
def walk(session, url: str, limit: int) -> tuple:
    """Scroll the rendered comment panel; douyin's API is signed.

    Unlike bilibili, the comments ARE in the DOM (``[data-e2e="comment-item"]``)
    and they grow by scrolling the app's own route container — measured 16 rows
    becoming 56 — while ``window.scrollTo`` does nothing at all. The panel's
    request carries ``a_bogus``/``msToken``, so there is no endpoint to call.

    “展开N条回复” threads ARE expanded and their replies are filed as their own rows
    (``父楼层`` = the parent's floor). Measured on the real profile
    (``backend/test_douyin_subreply_probe.py``): a *native* ``ActionChains`` click on the
    actual ``button...comment-reply-expand-btn`` opens the thread (~1 s async), and the
    replies render inline as ``.replyContainer`` children of the same comment-item. A synthetic
    ``.click()`` does NOT (React's delegated handler ignores it) — so this click is a real one,
    not a dispatched event, and the opener is matched by its “展开N条回复” text (after a real
    expand it reads “收起”, which both proves the open and stops a re-click from collapsing it).
    The walk re-reads the mounted items each round and dedups by (author, body, time), because
    douyin virtualises the list: an item scrolled past is unmounted, so a single final read
    would silently lose it.
    """
    post = aweme_id(url)
    if not post:
        session.log(t('comment.dyNoId', url=url))
        return [], DEAD
    route = route_of(url)
    if route == 'modal':
        # The link the user pasted IS the page whose comment panel is open (measured 2026-12-13 from a
        # screenshot of `jingxuan?modal_id=<id>`: 全部评论(439) on the right). Rewriting it to
        # /video/<id> sent a gallery id to /note/<id>, whose rail shows 相关推荐 and keeps the list
        # hidden — the reported "it never switches to 评论".
        target = url
    elif route == 'note':
        # A note page has no open comment panel; the same post's overlay does.
        target = overlay_link(post)
    else:
        target = f'https://www.douyin.com/video/{post}'
    session.get(target)
    mounted = _wait_for_panel(session)
    # The drawer is shut on arrival on a feed/overlay page: its items are absent or sit at 0×0, and the
    # site's own comment button is what opens it (measured by the user 2026-12-13). Ask either way.
    panel = _open_comment_panel(session)
    if panel == 'opened':
        mounted = True
    if mounted and panel == 'no-paint' and _open_comment_tab(session) not in ('already', 'clicked'):
        # Last resort: a rail whose tab is the only control. Named either way, never fatal — a mounted
        # list is still read by scrolling.
        session.log(t('comment.dyBehindTab'))
    if looks_blocked(session.body_head()):
        # A security-check body is 风控, not a dead session: latch it on the owning
        # crawler so the node reports “退避重试”, never “重新保存 Cookie” for a session
        # that may be perfectly fine.
        session.mark_risk_blocked()
        return [], BLOCKED
    reported = session.node_text('[data-e2e="feed-comment-icon"]')
    # The substitution test runs **before** the panel branch, not inside the “没挂载” arm: measured
    # 2026-09-28, the address can move to another video while the substitute's own panel mounts
    # happily, and a check that only fires on a failed mount would then walk the substitute's thread
    # and file every one of its comments under the link the user pasted. Same accident the detail
    # reader already refuses (``crawl.dy.detailSwapped``), same rule: a row nobody asked for is worse
    # than a missing one.
    shown = aweme_id(session.driver.current_url or '')
    if shown and shown != aweme_id(target):
        # The site served **another video**. Measured 2026-09-28, three visits to an id that cannot
        # exist: the address left ``/video/7000000000000000001`` for ``/jingxuan?modal_id=<other id>``
        # — a different substitute on every visit, and once the page printed “你要观看的视频不存在”
        # for a moment before bouncing, so the plate is not a reliable read while the address is.
        # The old shape called this BLOCKED and logged “该视频计有 1214 条评论” — a figure belonging
        # to the substitute — which the node then reported as “登录态疑似失效：COOKIE 可能过期” for a
        # batch whose next link crawled its comments one line later. A link the site cannot serve is
        # DEAD: that row is lost, the session is not accused, and nobody's counts are filed under
        # the address the user pasted.
        session.log(t('comment.dyGone', url=target, shown=shown))
        return [], DEAD
    if not mounted:
        if not reported:
            # Neither a panel nor the counter that would explain its absence:
            # that is not "no comments", and reporting it as one would hide a
            # dead session behind an empty table.
            # Douyin's captcha speaks in the tab TITLE (which ``looks_blocked``
            # on the body could not see), so ask the owning crawler directly: if
            # it is walled, this is 风控 (back off), not a cookie to re-save.
            if session.is_walled():
                session.mark_risk_blocked()
            session.log(t('comment.dyNoPanel', url=target))
            return [], BLOCKED
        session.log(t('comment.dyNone', url=target, n=parse_count(reported)))
        if parse_count(reported) == 0:
            # The counter says none exist: an answer, not a failed read.
            return [], OK
        # The video says it has comments and the list never opened — a page
        # we could not read, which must never arrive as an empty table.
        return [], BLOCKED
    # No round budget. The loop used to be ``for _round in range(40)``, which decided the size of a
    # thread: measured 2026-09-28 on a video whose own counter reads 3388, the walk stopped at 406 rows
    # because its fortieth screen came and went, and returned ``OK`` as though the thread were finished.
    # “怎么采不满” is exactly this shape, so what ends a douyin panel walk is the panel itself — a
    # screen that grows no further, or the user's 停止 / his 评论条数.
    #
    # The walk re-reads every MOUNTED comment each round (one JS round trip, not one per element),
    # because douyin virtualises the panel: an item scrolled past is unmounted, so a single final
    # read would lose it. Dedup by (author, body, time) makes the re-read idempotent. Each round also
    # opens any still-collapsed reply thread, so its replies are mounted before the next read sees it.
    threads: dict = {}  # parent key -> {'fields', 'subs', 'replies' (ordered reply-key -> fields)}
    seen_identity: set = set()  # every (author, body, time) filed once — virtualisation re-expands a
    # re-collapsed parent on a later round, which would otherwise re-attach its replies as duplicates.
    reply_seen: set = set()
    prev_count = 0
    quiet = 0
    last_logged = 0
    exit_reason = 'stuck'
    # 爬楼中楼 off: no 展开 is clicked and no reply row is filed. The walk then ends on the panel's
    # own growth evidence alone — a collapsed opener is only "more to read" when we mean to open it.
    with_replies = replies_wanted(session)
    while True:
        opened = _expand_reply_threads(session) if with_replies else 0
        items = session.driver.find_elements('css selector', '[data-e2e="comment-item"]')
        count = len(items)
        _absorb_threads(_read_threads(session), threads, reply_seen, seen_identity, with_replies)
        if len(threads) > last_logged:
            # The list can be scrolling behind another tab, so a silent panel looks like a frozen crawl;
            # a progress line each time something new lands is what makes the wait readable.
            last_logged = len(threads)
            session.log(t('comment.dyProgress', rows=last_logged))
        if session.may_stop():
            exit_reason = 'stopped'
            break
        if limit and len(threads) >= limit:
            exit_reason = 'target'
            break
        # The panel is drained only after QUIET_ROUNDS consecutive rounds in which nothing mounted and
        # no thread was left to open. Measured 2026-12-13 on a 440-comment gallery post: one scroll paid
        # out two rounds LATE (30 mounted → 30 → 95), so the old "one quiet round ends the walk" rule
        # stopped the crawl at its first screen and reported the post as having ten comments.
        grew = count > prev_count
        prev_count = count
        openers = with_replies and _has_collapsed_opener(session)
        if grew or opened or openers:
            quiet = 0
        else:
            quiet += 1
            if quiet >= QUIET_ROUNDS:
                exit_reason = 'stuck'
                break
        _scroll_panel(session)
        # One scroll is one beat: the panel's own mount time plus the interval the user
        # set between scrolls — this is the shared scroll pause, so 慢速采集 and a longer
        # scroll interval both reach THIS screen, the one after it, and so on. The other
        # ``session.nap`` calls in this engine are page-arrival budgets (render waits), not
        # politeness, and must stay unscaled — which is why this is the module-level
        # :func:`pacing.scroll_nap`, not the session's ``nap`` knob.
        pacing.scroll_nap(1.5)
    # Numbered once, over the whole thread (parent then its replies), because 楼层 is a continuous
    # floor across the panel and a reply's 父楼层 points back at that number — so it is assigned after
    # the walk, never per screen (AGENTS: a list is a document).
    rows, nested = rows_of_threads(threads, target)
    moved = aweme_id(session.driver.current_url or '')
    if rows and moved and moved != aweme_id(target):
        # The address moved while the panel was being walked, so every row above belongs to a video
        # nobody pasted. Discarded rather than filed: this is the same rule the hoisted check before
        # the walk applies, at the moment the walk is over and the cost already paid.
        session.log(t('comment.dyGone', url=target, shown=moved))
        return [], DEAD
    if not rows:
        # A panel of items that produced nothing is a parser or page problem,
        # never a fact about the video.
        session.log(t('comment.dyNoPanel', url=target))
        return [], BLOCKED
    declared = parse_count(reported)
    # ``nested`` is the UNCOLLECTED reply count (each parent's declared “展开N条回复” minus the
    # replies this walk actually opened and filed). Reply rows already sit in ``len(rows)``, so the
    # only thing still owed to the denominator is what could not be expanded. The gap therefore says
    # "the site counted this many and the table + unexpandable replies still fall short" — never
    # “这条视频就这么多” when it is not, and the exit reason keeps a user 停止 off the site's head.
    asked = bool(limit and len(rows) >= limit)
    # The site's denominator may be a ROUNDED label (“3.4万”): a gap against it is not proof of
    # a hole, so the cursor is only pinned when the label is an exact count.
    exact = exact_declared(reported)
    short = False
    if not with_replies:
        # The replies are the node's own omission, so only a hole in the TOP-LEVEL comments is a
        # shortfall; a table of parents is exactly what 爬楼中楼 off promised.
        top_gap = max(declared - len(rows) - nested, 0) if declared else 0
        if declared and top_gap and not asked:
            short = True
            session.log(
                t(
                    'comment.topLevelShort',
                    platform='douyin',
                    url=target,
                    declared=declared,
                    rows=len(rows),
                    skipped=nested,
                    gap=top_gap,
                )
            )
        elif nested and not asked:
            session.log(t('comment.repliesSkipped', platform='douyin', url=target, rows=len(rows), skipped=nested))
    elif declared and len(rows) + nested < declared and not asked:
        short = True
        session.log(
            t(
                'comment.dyShort',
                url=target,
                declared=declared,
                rows=len(rows),
                nested=nested,
                gap=declared - len(rows) - nested,
                reason=stop_reason_label(exit_reason),
            )
        )
    if short and exact:
        # The same rule every other adapter follows (AGENTS §6): a walk that came home short of
        # what the site counted is a HOLE, and the cursor must stop at it — otherwise the node
        # settles DONE over a gap it just printed and 继续 has nothing to replay for this link.
        session.mark_unproven(target)
    return (rows[:limit] if limit else rows), OK


def _expand_reply_threads(session) -> int:
    """Open every not-yet-tried “展开N条回复” thread once with a real (ActionChains) click.

    Clicks are batched and a single settle follows the round (not a per-opener wait): the reply request
    is signed and lands ~1 s after the click (user-measured), so one wait for the whole batch is what
    lets a reply-heavy thread finish instead of grinding. Returns how many it opened.
    """
    clicked = 0
    for btn in list(session.driver.find_elements('css selector', 'button')):
        if not EXPAND_RE.search(session.safe_text(btn)):
            continue
        with contextlib.suppress(Exception):
            if not session.driver.execute_script(MARK_JS, btn):
                continue
            session.driver.execute_script('arguments[0].scrollIntoView({block:"center"});', btn)
            ActionChains(session.driver).move_to_element(btn).pause(0.1).click().perform()
            clicked += 1
    if clicked:
        session.expand_nap(1.3)  # one settle for all the signed reply requests this round issued
        # A failed thread pops “评论已删除 / 不可见” — clear it so it can't block the rest of the panel.
        _dismiss_popup(session)
    return clicked


def _dismiss_popup(session) -> None:
    with contextlib.suppress(Exception):
        state = session.driver.execute_script(POPUP_CLOSE_JS)
        # No close control found but a dialog is up: ESC dismisses a modal (comment mode has no video
        # overlay to hit, and ESC only fires when a popup is actually present — never blind).
        if state == 'present':
            session.driver.find_element('css selector', 'body').send_keys('\ue00c')


def _has_collapsed_opener(session) -> bool:
    """A thread NOT yet tried is still on the panel → the walk has more to open. Once every thread
    has been tried (opened, or failed-and-skipped) this is False, so a stubborn “展开” that only
    pops “评论已删除” cannot hang the walk — it is tried once and then skipped for good."""
    return bool(session.driver.execute_script(UNTRIED_JS))


def _read_threads(session) -> list:
    with contextlib.suppress(JavascriptException):
        return session.driver.execute_script(THREADS_JS) or []
    return []


def _absorb_threads(readings, threads: dict, reply_seen: set, seen_identity: set, with_replies: bool = True) -> None:
    """Fold one round's mounted readings into the ordered thread map, filing each identity ONCE.

    The panel virtualises: a parent re-read each round it re-mounts (key makes it idempotent), and — the
    live bug this guards — a re-collapsed parent re-expands under another identity and would re-attach its
    replies. ``seen_identity`` (every author/body/time) is the single source of uniqueness across BOTH
    parents and replies, so over-collection is impossible: a comment that is really someone's reply, but
    that douyin also mounts as a top-level item, is skipped as a parent if its reply already landed.
    ``subs`` keeps the largest declared count seen (an early read can be pre-hydration).

    ``with_replies=False`` is 爬楼中楼 off: the parent keeps its declared reply count (the row's
    ``子回复数``) but its mounted replies are not filed, so no reply row reaches the table.
    """
    for one in readings or []:
        author, content, when, region, likes, subs, facts = read_comment(one)
        # A comment that is only a picture/emoji/video prints no text at all — its innerText is the
        # author, the date and the counters. Dropping it for an empty 评论内容 lost exactly the rows
        # the 类型 column exists for, so the row stays when it carries media.
        if not content and not (facts['pictures'] or facts['emoji'] or facts['video']):
            continue
        cid = str(one.get('id') or '')
        # The site's own comment id when the item prints one; the content triple only when it does
        # not. Keeping the id in the key is what lets two identical "谢谢" from one person stay two
        # rows, and what keeps a resume from re-storing a comment whose like count moved.
        key = ('cid', cid) if cid else (author, content, when)
        if key in threads:
            threads[key]['subs'] = max(threads[key]['subs'], subs)
            merge_media(threads[key]['media'], {'media': facts})
        elif key in reply_seen:
            # This comment is already filed as a reply under another parent — not a top-level thread;
            # skip it (and its nested replies, which are the same comments) so it appears exactly once.
            continue
        else:
            seen_identity.add(key)
            threads[key] = {
                'author': author,
                'content': content,
                'when': when,
                'region': region,
                'likes': likes,
                'subs': subs,
                'cid': cid,
                'media': facts,
                'replies': {},
            }
        slot = threads[key]
        if not with_replies:
            continue
        for reply in one.get('replies') or []:
            # The newer reader answers ``{text, id, blocks, pictures}``; a plain string is still
            # accepted so a probe or an older fixture keeps working (and simply has no id).
            reading = reply if isinstance(reply, dict) else {'own': reply}
            ra, rc, rw, rr, rl, _rs, rfacts = read_comment(reading)
            if not rc and not (rfacts['pictures'] or rfacts['emoji'] or rfacts['video']):
                continue
            rkey = ('cid', str(reading.get('id') or '')) if reading.get('id') else (ra, rc, rw)
            if rkey in seen_identity or rkey in slot['replies']:
                continue
            seen_identity.add(rkey)
            reply_seen.add(rkey)
            slot['replies'][rkey] = {
                'author': ra,
                'content': rc,
                'when': rw,
                'region': rr,
                'likes': rl,
                'cid': str(reading.get('id') or ''),
                'media': rfacts,
            }


#: How many consecutive rounds may add nothing before the panel is believed drained. Measured
#: 2026-12-13 on a 440-comment gallery post: a scroll pays its rows out two rounds late (30 mounted →
#: 30 → 95), so one quiet round is the site still fetching, not the end of the thread.
QUIET_ROUNDS = 3


#: The site's own comment button (the counter bubble beside 点赞): the drawer the user opens by hand.
COMMENT_BUTTON = '[data-e2e="feed-comment-icon"]'


def _painted(element) -> bool:
    """Whether an element is actually laid out (a list behind another tab measures 0×0)."""
    try:
        size = element.size or {}
    except Exception:
        return False
    return bool(size.get('width', 0) and size.get('height', 0))


def _open_comment_tab(session) -> str:
    """Open the site's 评论 tab, whose list is otherwise mounted but invisible and unscrollable.

    Measured 2026-12-13 by the user: on a gallery post the right rail stays on 相关推荐, the comment list
    is in the DOM at 0×0, and NOTHING scrolls until a person clicks 评论 — after that the list scrolls
    normally. No single element answers a small-text query, so the label is located by its TEXT RECT and
    the element drawn at those letters is clicked with a normal WebDriver click.
    Returns ``'already'`` / ``'clicked'`` / ``'no-tab'`` / ``'no-paint'`` so the console can say what
    happened instead of the crawl looking frozen.
    """
    items = session.driver.find_elements('css selector', '[data-e2e="comment-item"]')
    if items and _painted(items[0]):
        return 'already'
    hits = []
    with contextlib.suppress(JavascriptException):
        hits = session.driver.execute_script(FIND_TAB_JS) or []
    for hit in hits:
        try:
            x, y = int(hit.get('x') or 0), int(hit.get('y') or 0)
        except (AttributeError, TypeError, ValueError):
            continue
        if not x or not y:
            continue
        # Ask the page which element is drawn at those letters, then click it with a normal WebDriver
        # click — no injected input events, so this is the same path every other click in the crawler takes.
        element = None
        with contextlib.suppress(JavascriptException):
            element = session.driver.execute_script(
                'return document.elementFromPoint(arguments[0], arguments[1]);', x, y
            )
        if element is None:
            continue
        try:
            ActionChains(session.driver).move_to_element(element).pause(0.1).click().perform()
        except Exception:
            try:
                element.click()
            except Exception:
                continue
        if feed.wait_for(
            lambda: any(
                _painted(el) for el in session.driver.find_elements('css selector', '[data-e2e="comment-item"]')[:2]
            ),
            1,
            timeout=pacing.click_wait(4.0),
            tick=0.5,
        ):
            return 'clicked'
    return 'no-tab' if not hits else 'no-paint'


def _open_comment_panel(session) -> str:
    """Click the site's own comment button so the comment drawer opens, then wait for its list.

    Measured by the user 2026-12-13: a post page (the feed overlay included) opens with the comment
    drawer CLOSED — a person clicks the comment counter to see 全部评论, and only then does the list
    appear and scroll. The list's ITEMS can already be in the DOM at 0×0 while the drawer is shut, so
    "items exist" is not "it is open": the painted box is the answer, and the button is clicked when the
    box is empty. ``[data-e2e="feed-comment-icon"]`` is the site's own hook for that button (the same one
    this adapter reads the declared count from), so the click is addressed, never guessed by text.
    Returns ``'already'``, ``'opened'``, ``'no-button'`` or ``'no-paint'``.
    """
    items = session.driver.find_elements('css selector', '[data-e2e="comment-item"]')
    if any(_painted(el) for el in items[:3]):
        return 'already'
    button = None
    for el in session.driver.find_elements('css selector', COMMENT_BUTTON):
        try:
            if el.is_displayed():
                button = el
        except Exception:
            continue
    if button is None:
        return 'no-button'
    try:
        ActionChains(session.driver).move_to_element(button).pause(0.1).click().perform()
    except Exception:
        try:
            button.click()
        except Exception:
            return 'no-button'
    painted = feed.wait_for(
        lambda: any(
            _painted(el) for el in session.driver.find_elements('css selector', '[data-e2e="comment-item"]')[:3]
        ),
        1,
        timeout=pacing.click_wait(6.0),
        tick=0.5,
    )
    return 'opened' if painted else 'no-paint'


def _wait_for_panel(session, timeout: float = 24.0) -> bool:
    """Poll until the comment list actually holds items.

    Measured: the ``[data-e2e="comment-list"]`` container mounts on the route *before* its first comment
    is rendered, so treating the container as "mounted" let a crawl read an empty list, break out of the
    loop on the first pass and return zero rows as a success. The item is the evidence.
    """
    ticks = max(1, int(timeout / 2.0))
    for _ in range(ticks):
        if session.driver.find_elements('css selector', '[data-e2e="comment-item"]'):
            return True
        pacing.poll_tick(2.0)
    return False


def _scroll_panel(session) -> bool:
    """Scroll whatever really scrolls on this page (the route container).

    Returns whether the panel grew. The settle wait is polled here rather
    than delegated to ``session.nap``: the rows mount asynchronously, so a
    caller that stubs the nap (any test, and any caller that wants a fast
    run) would read the pre-scroll count, conclude the list was exhausted
    and stop after one screen — which is exactly how a 5-row crawl of a
    2000-comment video once happened.

    The scroll itself is the shared one (:func:`engine.feed.jump_to_bottom`)
    because the douyin 作品 grid pages off the same route container and needs
    the identical surface hunt; a second copy of this loop is what the engine
    rule exists to prevent.
    """

    def count() -> int:
        return len(session.driver.find_elements('css selector', '[data-e2e="comment-item"]'))

    before = count()
    with contextlib.suppress(Exception):
        feed.jump_to_bottom(session.driver, '[data-e2e="comment-list"]')
    return bool(feed.wait_for(count, before + 1, timeout=pacing.scroll_wait(6.0), tick=0.5) > before)
