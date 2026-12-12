"""Reading one douyin post off the DOM: the in-page overlay, and the post's own page.

Measured 2026-09-30 (``scratchpad/dy_phase0.log``): clicking a
``user-post-list a[href*="/video/<id>"]`` swaps the URL to ``…?modal_id=<id>`` while
``document navigated: False`` — the slide renders its own counters, caption and author in the same
document. That makes it a different job from walking the grid: the grid code answers "how do I get
more cards" and this answers "how do I read this card without spending a page load on it". The cost
difference is the whole reason it exists — a 20-video author walk used to pay 20 navigations and now
pays one, and the walk's ``visited`` assertions are exactly that claim.

The same file owns the other way to read one post: :meth:`_detail_row`, which opens the post's own
page. Both are "one post in, one row out": they hit the same ``data-e2e`` names and build the row with
the same :func:`crawlers.platforms.douyin.rows.post_row`. A 帖子正文 link has no grid to click and
needs the page route; a search-result link carries ``modal_id`` and needs the overlay.

Why a mixin and not free functions taking the crawler: nothing here changes name or call site, so the
seams stay exactly where the suite put them. ``tests/integration/test_douyin_crawler.py`` models the
overlay **at the driver** — a click opens its modal state, ESC dismisses it, and the active-slide read
answers the scoped script — which means the real code in this file is what runs in those 93 cases, and
they passed without one test being retargeted. A free-function form would have moved every call in the
walk for no measured gain, and the page-load invariants the fake records (``visited``,
``container_jumps``) would then be reading a walk whose shape nobody had re-checked.
"""

import contextlib
import logging
from collections.abc import Callable

from crawlers.engine import feed, pacing
from crawlers.platforms.douyin import rows
from i18n import t

logger = logging.getLogger(__name__)


class DouyinOverlayMixin:
    """One video read off the in-page overlay. The host supplies the driver and the selectors.

    The annotations below are the contract with the hosting crawler — declared, not invented: each is
    defined on :class:`~crawlers.platforms.douyin.crawler.DouyinCrawler`, and naming them here is what
    lets a reader (and a static checker) see what this code depends on without opening the other file.
    """

    driver: object
    ACTIVE_SLIDE: str
    ESC_KEY: str
    MODAL_ID_RE: object
    MODAL_WAIT: float
    PROFILE_ANCHOR: str
    VIDEO_HREF: object
    _profile_totals: tuple
    _current_url: Callable[[], str]

    #: Returned by :meth:`_modal_row` when the overlay simply would not open on this card — the id is
    #: left unpaid so a later scroll round may re-surface it, instead of paying a navigation to chase it.
    DEFER = object()

    def _modal_open(self) -> bool:
        """Is an overlay currently up? Active slide node, or a ``?modal_id=`` in the URL."""
        try:
            if self.driver.find_elements('css selector', self.ACTIVE_SLIDE):
                return True
        except Exception:
            return False
        return bool(self._active_modal_id())

    def _close_modal(self) -> bool:
        """Dismiss the overlay with ESC and VERIFY it went — a blind ESC is not "closed".

        Returns whether the overlay is gone. A stuck overlay would cover the next card, so the
        caller needs the true answer rather than hope; ESC is sent, a short bounded re-check polls
        for it, then ESC fires once more before giving up.
        """
        for _ in range(2):
            with contextlib.suppress(Exception):
                self.driver.find_element('css selector', 'body').send_keys(self.ESC_KEY)
            if feed.wait_for(lambda: not self._modal_open(), 1, timeout=pacing.click_wait(3.0), tick=0.5):
                return True
        return not self._modal_open()

    def _find_card(self, aweme_id: str):
        """The profile-grid anchor whose OWN id equals *aweme_id* — matched by parsed id, not a
        substring, so a 19-digit id that merely prefixes another cannot return the wrong card."""
        for el in self.driver.find_elements('css selector', self.PROFILE_ANCHOR):
            with contextlib.suppress(Exception):
                match = self.VIDEO_HREF.search(str(el.get_attribute('href') or ''))
                if match and match.group(1) == str(aweme_id):
                    return el
        return None

    def _open_modal(self, aweme_id: str) -> bool:
        """Click this id's grid card so the overlay opens on it; no navigation to chase a missing card.

        Returns True only when the overlay is showing THIS id and its slide has painted. A card the
        grid has virtualised away is NOT recovered by re-navigating the profile (that is the storm
        this whole change removes) — it returns False, and the caller defers the id to a later round
        where scrolling may re-surface it.
        """
        card = self._find_card(aweme_id)
        if card is None:
            return False
        try:
            self.driver.execute_script('arguments[0].scrollIntoView({block:"center"});', card)
            card.click()
        except Exception:
            return False
        # The overlay swaps the URL to modal_id=<id> with no document navigation; wait only as long
        # as a slide should need to paint, and require it be THIS id, never a neighbour.
        return bool(
            feed.wait_for(
                lambda: self._active_modal_id() == str(aweme_id) and self._slide_painted(),
                1,
                timeout=pacing.click_wait(self.MODAL_WAIT),
                tick=0.5,
            )
        )

    def _slide_painted(self) -> bool:
        """The active slide has real content (a caption or a counter) — one read, not two."""
        facts = self._active_facts()
        return bool(facts.get('desc') or facts.get('digg'))

    def _active_modal_id(self) -> str:
        """The id the overlay is currently showing (from ``?modal_id=``), or ''."""
        match = self.MODAL_ID_RE.search(self._current_url() or '')
        return match.group(1) if match else ''

    def _active_facts(self) -> dict:
        """Read the ACTIVE slide only — the neighbour ``feed-item`` is in the DOM and must not mix in.

        Counters carry by their own ``data-e2e`` names exactly as on the standalone page; 正文 comes
        from ``video-desc`` and 作者/发布时间 are parsed from ``video-info`` (``@name · date · #tags``).
        Returns an empty dict when there is no active slide (overlay not open / refused).
        """
        script = """
        var root = document.querySelector(arguments[0]);
        if (!root) { return {}; }
        function t(sel) {
          var el = root.querySelector(sel);
          return el ? (el.innerText || '').trim().replace(/\\s+/g, ' ') : '';
        }
        return {
          digg: t('[data-e2e="video-player-digg"]'),
          comment: t('[data-e2e="feed-comment-icon"]'),
          collect: t('[data-e2e="video-player-collect"]'),
          share: t('[data-e2e="video-player-share"]'),
          desc: t('[data-e2e="video-desc"]'),
          info: t('[data-e2e="video-info"]'),
          nickname: t('[data-e2e="feed-video-nickname"]'),
          pictures: (function () {
            var out = [], imgs = root.querySelectorAll('img[src]');
            for (var i = 0; i < imgs.length; i++) { out.push(imgs[i].getAttribute('src') || ''); }
            return out;
          })(),
          video: !!root.querySelector('video')
        };
        """
        with contextlib.suppress(Exception):
            found = self.driver.execute_script(script, self.ACTIVE_SLIDE)
            if isinstance(found, dict):
                return found
        return {}

    def _overlay_row(self, aweme_id: str) -> dict | None:
        """Read the ACTIVE slide into a row (the caller has already proven it is this post)."""
        facts = self._active_facts()
        text = facts.get('desc') or ''
        publish = rows.publish_from_info(facts.get('info') or '')
        nickname = (facts.get('nickname') or '').lstrip('@').strip()
        followers, liked = self._profile_totals
        row = rows.post_row(
            {**facts, 'text': text, 'publish': publish, 'author': nickname, 'followers': followers, 'liked': liked},
            aweme_id,
        )
        if row is None:
            # Identity is the caption or its date — an overlay still hydrating has neither, and an
            # empty row is not data no matter whose counters briefly rendered.
            logger.warning(t('crawl.dy.detailNoIdentity', i=aweme_id))
        return row

    def _linked_modal_row(self, aweme_id: str, url: str) -> dict | None:
        """Open a pasted search/feed link AS GIVEN so the site shows the post in its own overlay.

        A search-result link carries ``modal_id=<id>`` and the page opens that post in the same
        overlay a profile card does — which is the only route measured to serve a 图文 post's gallery
        (a bare ``/note/`` navigation is often answered with the captcha interstitial). Returns None
        when the overlay did not show THIS id, so the caller can fall back to the post's own page.
        """
        self.open(url)
        if not feed.wait_for(
            lambda: self._active_modal_id() == str(aweme_id) and self._slide_painted(),
            1,
            timeout=pacing.click_wait(self.MODAL_WAIT),
            tick=0.5,
        ):
            return None
        try:
            return self._overlay_row(aweme_id)
        finally:
            self._close_modal()

    def _modal_row(self, aweme_id: str) -> dict | None:
        """One row read off the overlay, or :attr:`DEFER` if it would not open (never a navigation).

        An un-clickable card is DEFERRED — the grid virtualises, and the old walk re-navigated the
        profile to chase it, which is exactly the page-load storm this change removes. Opening the
        overlay on THIS id and reading the active slide is the only path here; ``get_detail`` keeps
        the standalone navigation for a single pasted URL, which has no grid to click.
        """
        if not self._open_modal(aweme_id):
            return self.DEFER
        try:
            shown = self._active_modal_id()
            if shown and shown != str(aweme_id):
                # The active slide is a different video than the card we asked for — a wrong row is
                # data, so refuse it; deferring lets the next look try this id again.
                logger.warning(t('crawl.dy.detailSwapped', i=aweme_id, shown=shown))
                return self.DEFER
            return self._overlay_row(aweme_id)
        finally:
            self._close_modal()

    # ─── one post's own page ──────────────────────────────────────────

    def get_detail(self, url: str) -> dict | None:
        """One post by its own link: a video page, a 图文 note page, or a search-result modal link.

        帖子正文's reader. Measured 2026-12-13, the three link shapes do NOT read the same way:

        * a search-result link (``…&modal_id=<id>``) opens the post in the site's overlay **as given**,
          and that overlay is what serves a 图文 gallery;
        * a ``/note/<id>`` page renders the author and the pictures but no counters, caption or publish
          date, so reading it alone yields no row — the same id asked for as ``?modal_id=<id>`` is the
          post in the overlay, with every field;
        * a video's own ``/video/<id>`` page is the cheapest and fully rendered route, EXCEPT when it
          answers with a redirect to ``/note/<id>`` (the site does that for a 图文 id pasted as video).

        So the overlay is tried first for the overlay and note shapes, and second for a video shape
        whose page named nothing. Each attempt is a real page load, and the fallback is the post's own
        page — a link that answers nothing is still skipped by name, never stored as a guess.
        """
        aweme_id = rows.aweme_id(url)
        if not aweme_id:
            return None
        route = rows.route_of(url)
        if route == 'modal':
            row = self._linked_modal_row(aweme_id, url)
            return row if row is not None else self._detail_row(aweme_id)
        if route == 'note':
            row = self._linked_modal_row(aweme_id, rows.overlay_link(aweme_id))
            return row if row is not None else self._detail_row(aweme_id, note=True)
        row = self._detail_row(aweme_id)
        if row is None and rows.route_of(self._current_url() or '') == 'note':
            # A 图文 id pasted as ``/video/<id>`` is answered with a redirect to ``/note/<id>``, and
            # that page renders no counters or caption (measured 2026-12-13) — so the site itself is
            # saying "this is a gallery". Its readable route is the overlay, tried once, never for a
            # video page that merely failed to render (that would double every page load).
            row = self._linked_modal_row(aweme_id, rows.overlay_link(aweme_id))
        return row

    def _detail_row(self, aweme_id: str, note: bool = False) -> dict | None:
        """Open one post's own page and read the counters that name themselves.

        ``_ROUTER_DATA`` is undefined on this build and ``#RENDER_DATA`` holds
        only ``{app}``, so the numbers come from the DOM — and only from the
        ``data-e2e`` attributes that state what they count. The 播放数 column is
        deliberately absent: ``detail-video-info``'s second number equals the 点赞
        counter, so it *is* the like count, and publishing it as 播放数 would be a
        wrong figure with a plausible column name.

        ``note`` opens ``/note/<id>`` — a 图文 post's own route. Its readiness is a caption, a date
        OR a gallery picture, because the publish label the video page prints is not promised there.
        """
        # Taken from the call, not from ``navigation_settled``: ``check_login_wall``
        # below may navigate again, and by the time the line is written the stored fact
        # would no longer be about this page.
        link = f'https://www.douyin.com/{"note" if note else "video"}/{aweme_id}'
        settled = self.open(link)
        # A 图文 post's `/video/<id>` link is answered by a redirect to `/note/<id>`, so the page we
        # ENDED on decides which readiness answer applies — not the route we asked for.
        note = note or rows.route_of(self._current_url()) == 'note'
        ready = (
            feed.wait_for(
                lambda: bool((f := self._driver_facts()).get('info') or f.get('publish') or f.get('pictures')),
                1,
                timeout=pacing.wait(20.0),
                tick=1.0,
            )
            if note
            else self._wait_for_text(('发布时间',), timeout=20.0)
        )
        if not ready:
            self.check_login_wall(link)
            if self._is_walled() and not self.login_wall:
                # One row's wall, said as a wall. Measured 2026-09-28: a search of “旅行攻略” opened 39
                # detail pages and 15 came back “验证码中间页” — those ids are 图文 posts, whose route the
                # site refuses for this browser while the video pages round it answer perfectly (the card
                # itself always links ``/video/<id>``; the redirect to ``/note/<id>`` is what gives it away).
                # “没有渲染出数据” was therefore a wrong sentence about a real event, and the wrong sentence
                # invites the wrong repair. It is NOT the session either: latching ``login_wall`` here would
                # hand the whole node to “COOKIE 可能过期” while the next card crawls fine, so the flag is
                # read but not set, and the walk keeps going — this single post is refused, the crawl moves on.
                logger.warning(t('crawl.dy.detailWalled', i=aweme_id))
                return None
            # Two different complaints. "No data rendered" says the page arrived and
            # published nothing; "the page never finished loading" says the request is
            # still owed — which is what a slow connection actually produces, and the
            # row may well be there on a retry.
            logger.warning(
                t('crawl.dy.detailSlow', i=aweme_id) if not settled else t('crawl.dy.detailEmpty', i=aweme_id)
            )
            return None
        shown = rows.aweme_id(self.driver.current_url or '')
        if shown and shown != str(aweme_id):
            # The address the browser ended on is not the post this row was asked for. Measured 2026-09-28
            # on ``7664182466315794939`` (a 图文 id): the walk landed on ``/video/7029265830722489634`` — a
            # real, fully-published video that has nothing to do with the search — and every field on that
            # page (文案, 发布时间, the four counters, the author) belonged to somebody else's post. Filed
            # anyway, the table would claim "this is the video the list linked" under a link that opens
            # another one; the user watched that happen on screen before any test described it. Read after
            # the wait and before anything is taken from the page, so the address, the settled content and
            # this judgement are all about the same document. Refused by name with both ids: a missing row
            # is a gap the walk can still be asked about, a wrong row is data.
            logger.warning(t('crawl.dy.detailSwapped', i=aweme_id, shown=shown))
            return None
        facts = self._driver_facts()
        info_lines = [line.strip() for line in str(facts.get('info') or '').split('\n') if line.strip()]
        related = rows.author_from_related(str(facts.get('related') or ''))
        # Measured twice on 2026-09-28, and the second reading corrected the first: the creator's name is
        # the text of ``[data-e2e="user-info"] a[href*="/user/<sec_uid>"]``, and the ``related-video`` block
        # *begins* with that same block (``白水鉴心 |  | 粉丝4399获赞341.9万 |  | 关注``), so it is the fallback
        # that also carries the two account totals. The morning's read — that the block had stopped
        # rendering — was taken on a page still hydrating, which is the same condition that filled 作者 with
        # a rail creator and let an empty row through the old guard; hence the scoping in
        # :meth:`_driver_facts` and the identity test in :func:`rows.post_row`.
        row = rows.post_row(
            {
                **facts,
                'text': info_lines[0] if info_lines else '',
                # 标题 is the document title on this site, and the caption is the fallback.
                'title': self._title().removesuffix(' - 抖音').strip(),
                'publish': rows.clean_publish(facts.get('publish')),
                'author': str(facts.get('author') or '').strip() or related[0],
                # The creator's totals come from that one block and nowhere else on the page: measured,
                # the words 粉丝/获赞 also appear as bare nav labels with no figure beside them, so a 0
                # read from one of those would be a count saying “这个账号没人关注”.
                'followers': related[1] or '',
                'liked': related[2] or '',
            },
            aweme_id,
        )
        if row is None:
            # Identity is the caption, its date or a gallery picture — **not** the author. Measured
            # 2026-09-28: a page still hydrating handed over an id, four zero counters and a 作者 read
            # off the recommendation rail, and an author-or-date guard let it through and consumed a
            # slot of the user's target. An empty row is not data no matter whose name is on the page.
            logger.warning(t('crawl.dy.detailNoIdentity', i=aweme_id))
        return row

    def _driver_facts(self) -> dict:
        """Every self-describing counter on the open post page, in one pass."""
        script = """
        function txt(sel) {
          var el = document.querySelector(sel);
          return el ? (el.innerText || '').trim() : '';
        }
        function author() {
          // The creator block, by its own name. A document-wide ``a[href*=\"/user/\"]`` scan is NOT that:
          // measured 2026-09-28 on a page still hydrating, the first bare sec_uid anchor with text on the
          // document belonged to the recommendation rail, so the row was stored with a stranger's shop
          // account as its 作者 (“青小鲜三门青蟹 海鲜礼包” on a video by 白水鉴心). The rail is rendered
          // before the header on a slow page, so the order that saves the caption's owner can also hand
          // over somebody else's name — and a wrong figure under a plausible column is the harm this
          // repo refuses elsewhere (see why there is no 播放数).
          var scope = document.querySelector('[data-e2e="user-info"]');
          if (!scope) return '';
          var links = scope.querySelectorAll('a[href*="/user/"]');
          for (var i = 0; i < links.length; i++) {
            var href = links[i].href || '';
            var name = (links[i].innerText || '').trim();
            if (name && /^https:\\/\\/www\\.douyin\\.com\\/user\\/[A-Za-z0-9_-]{20,}$/.test(href)) return name;
          }
          return '';
        }
        return {
          digg: txt('[data-e2e="video-player-digg"]'),
          comment: txt('[data-e2e="feed-comment-icon"]'),
          collect: txt('[data-e2e="video-player-collect"]'),
          share: txt('[data-e2e="video-player-share"]'),
          info: txt('[data-e2e="detail-video-info"]'),
          publish: txt('[data-e2e="detail-video-publish-time"]'),
          author: author(),
          related: txt('[data-e2e="related-video"]'),
          // The post's own pictures (图文帖). The filter is the tag the site serves them under, not a
          // class: measured 2026-12-12, a gallery image is ``…~tplv-dy-aweme-images…&biz_tag=aweme_images``
          // while a comment's picture says ``aweme_comment``. A video's poster is not a post picture, so
          // the video flag lets the row builder drop pictures for a video post.
          pictures: Array.prototype.map.call(document.querySelectorAll('img[src]'), function (el) {
            return el.getAttribute('src') || '';
          }),
          video: !!document.querySelector('video')
        };
        """
        with contextlib.suppress(Exception):
            found = self.driver.execute_script(script)
            if isinstance(found, dict):
                return found
        return {}
