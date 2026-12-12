import logging
import re
from urllib.parse import quote, urljoin

from selenium.common.exceptions import NoSuchElementException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as ec
from selenium.webdriver.support.ui import WebDriverWait

from crawlers.core.crawler import UNDER_TARGET, Crawler, as_index
from crawlers.engine import feed, media, pacing, times
from crawlers.engine.counters import has_count, parse_count
from crawlers.platforms.xiaohongshu.rows import note_id, with_feed_source
from i18n import t

logger = logging.getLogger(__name__)


class XiaohongshuCrawler(Crawler):
    """Scrapes xiaohongshu's search results and the notes behind them.

    Two post modes share one crawler. ``search`` (帖子标题) harvests the search grid and emits one
    row per card; ``posts_body`` (帖子正文) opens each note link and reads the note body and its
    data. The search grid is an infinite scroll of ``section.note-item`` cards, and every card
    already carries the note link, title, author and like count. The note *body* only exists on
    the detail page, and a detail page costs a navigation.

    In ``search`` the card-only walk emits a row per note as soon as that card is read, and it
    stops the moment the target is met instead of pre-collecting a link list. A combined
    "search + open every note" crawl is two chained modes: ``search`` → ``posts_body``.

    A note link is only openable with its ``xsec_token`` (without it the site
    answers 安全限制 / 404), so the tokenised URL is kept as ``笔记链接`` and the
    session-independent note id goes into ``笔记ID`` for cross-run comparison.
    """

    domain = 'www.xiaohongshu.com'
    # explore (not /login): with valid cookies it renders content immediately for a
    # cookie refresh; expired sessions get xiaohongshu's own login prompt there.
    login_url = 'https://www.xiaohongshu.com/explore'

    CARD_SELECTOR = 'section.note-item, .note-item'
    LINK_SELECTORS = ('a.cover', '.footer .title a', 'a[href*="/search_result/"]')
    #: The note's own media facts. Measured 2026-12-12 on one 图文 note and one video note:
    #: ``#noteContainer`` says ``data-type="normal"`` / ``"video"``, the picture note mounts
    #: each image twice (a real swiper slide plus its duplicate clone, both carrying the same
    #: ``data-swiper-slide-index``) and prints ``1/2``, and an emoji in the caption is
    #: ``img.note-content-emoji`` inside the description rather than a character.
    NOTE_CONTAINER = '#noteContainer'
    NOTE_SLIDES = '.note-slider .swiper-slide[data-swiper-slide-index]'
    NOTE_VIDEOS = '.media-container video, .note-slider video'
    NOTE_EMOJI = '#detail-desc .note-content-emoji'
    NOTE_IMAGES = '.media-container img, .note-slider img'
    NOTE_WAIT = 2.5
    CARD_WAIT = 1.5
    SCROLL_STEPS = 3
    STUCK_ROUNDS = 3
    POLITE_BASE = 0.9
    POLITE_SPREAD = 0.3

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        #: Notes this session has opened. The page-to-page interval is paid before the
        #: SECOND and later ones only — a batch's first page has nothing to follow, and a
        #: resumed cursor landing on one note pays nothing either.
        self._notes_opened = 0

    def search(self, keyword: str, target_count: int = 50, **_kwargs):
        resume = self.resume_of(_kwargs)
        have = self.collected()
        if have:
            logger.info(t('crawl.resume_have', n=have))
        if have >= target_count:
            logger.info(t('crawl.xhs.target_reached', n=target_count))
            return self.results()

        encoded = quote(keyword)
        url = f'https://www.xiaohongshu.com/search_result?keyword={encoded}&source=web_explore_feed&type=51'
        logger.info(t('crawl.xhs.start', kw=keyword, n=target_count))
        # ``open`` and not ``driver.get``: this is the crawl's first navigation, and a
        # renderer that answers late is a page still building rather than a failed run.
        # Straight from the driver that moment arrived as a raw
        # ``TimeoutException: Timed out receiving message from renderer`` out of the node,
        # instead of the honest ``crawl.xhs.page_timeout`` line the poll below writes.
        self.open(url)
        logger.info(t('crawl.xhs.url', url=url))
        # Adaptive: the grid renders as soon as the API answers, so a fixed
        # 15 s block is pure loss on a warm session.
        found = self._wait_for_count(self._card_count, 1, timeout=self.NOTE_WAIT * 4)
        # Stop on EITHER refusal, not just a login redirect. xiaohongshu walls a
        # replayed session (docs red line: "walled within minutes"), and it answers
        # that with a 风控 page that sets ``risk_blocked`` but is NOT a login page —
        # so the old ``check_login_wall``-only test let the crawl fall through,
        # scroll a zero-card grid, and file an empty table that read as "this keyword
        # found nothing". zhihu and douyin already gate on ``login_wall or
        # risk_blocked``; this is the same rule.
        if not found and self.check_intercept(url) != 'ok':
            return self.results()
        logger.info(t('crawl.xhs.page_ready') if found else t('crawl.xhs.page_timeout'))

        # The resume identity is the session-independent 笔记ID, seeded from the rows this node already
        # stored — NOT the tokenised link (a later scroll can hand the same note with a different token,
        # so keying on the token re-pays it), and NOT a list inside the cursor. §6 U5: a cursor records
        # position, not content — the old ``links=sorted(seen)`` meant one failed note was silently
        # skipped on *every* later resume (the wechat/youtube fixes removed the same shape).
        seen: set[str] = self._collected_ids()
        self.mark_position(keyword=keyword, scanned=as_index(resume.get('scanned')), done=have)
        logger.info(t('crawl.xhs.links', n=len(seen)))

        # The grid is a VIRTUALISED feed (measured 2026-09-29: 22 cards at first read, then a
        # flat ~8 as scrolling swaps card *identities* rather than appending — new 笔记ID enter
        # the DOM, old ones leave). So the walk is keyed on ``_window_key`` — the ids ON SCREEN,
        # which turn over while the node count does not — and the ``seen`` set filed into it by
        # :meth:`_card_row` is what de-dupes each screen read whole. Keying on ``_card_count``
        # growth is §6 U3's silent under-collect: a recycling feed looks exhausted after one
        # screen and stops. This is the same ``feed.walk_feed`` zhihu/bilibili/X run on, so the
        # walk lives in one place (it used to be a second copy here).
        def mark(_progress):
            # ``scanned`` is a running count of distinct notes consumed — a POSITION, never the
            # id list (the rows themselves are the resume skip-set; §6 U5).
            self.mark_position(scanned=len(seen), done=self.collected())

        result = feed.walk_feed(
            self._mounted_cards,
            lambda card, index: self._card_row(card, seen),
            self._emit_note,
            scroll=lambda: self.scroll_down(steps=self.SCROLL_STEPS),
            target=target_count,
            collected=self.collected,
            window=self._window_key,
            mark=mark,
            stopped=lambda: self.login_wall or self.risk_blocked or self.may_stop(),
            stuck_rounds=pacing.rounds(self.STUCK_ROUNDS),
            settle_wait=pacing.scroll_wait(self.CARD_WAIT),
        )

        # U1 migration: xiaohongshu's grid publishes NO total and NO end-of-list marker the code
        # can read, so a walk that stopped growing below the ask NEVER proves supply ran out — a
        # soft throttle mimics it exactly (docs/crawler_notes.md). A shortfall is therefore filed
        # ``UNDER_TARGET`` (the executor refuses it by name and keeps it resumable) rather than
        # left ``end_reason=None``, which used to let it settle clean. 停止 / a wall / a risk
        # bounce are NOT convicted here: the executor raises 风控 on ``risk_blocked``, and 停止 is
        # counted in its own bucket — this gate must only fire for an unexplained shortfall.
        # ``walk_feed``'s own ``result.stopped_reason`` is a self-summary of our loop and can never
        # license this — ``Crawler.note_end`` refuses a non-site reason by construction.
        if self.collected() < target_count and not (self.login_wall or self.risk_blocked or self.may_stop()):
            self.note_end(UNDER_TARGET, scanned=result.scanned, kept=result.kept, refused=result.refused)

        logger.info(t('crawl.xhs.collect_done', n=len(seen)))
        logger.info(t('crawl.xhs.finished', n=self.collected()))
        return self.results()

    def posts_body(self, urls: list | None = None, **_kwargs):
        """帖子正文：open each note link and read its body and data, one row per link.

        The link-list form mirrors 评论采集 (``urls``, feedable from an upstream column) but the
        walk is NOT the comment engine: one note page per link, one body row out, no comment panel.
        Full comments belong on the ``comments`` mode.

        Resume is position-only, like ``wechat``: the cursor carries ``url_total``/``url_index``/
        ``done`` and never the link list (§6 U5); ``url_index`` advances past a link only once it
        produced a row — a dead note (``crawl.xhs.deadNote``: 安全验证 / timeout / token expired)
        names itself, yields no row, leaves a hole at its position, and the walk keeps going. A
        stopped crawl and a session wall settle upstream; this handler makes no under-target claim
        (a link list has no site-attested total).
        """
        resume = self.resume_of(_kwargs)
        links = [str(u).strip() for u in (urls or []) if str(u).strip()]
        start_index = as_index(resume.get('url_index'))
        have = self.collected()
        if have:
            logger.info(t('crawl.resume_have', n=have))
        total = len(links)
        logger.info(t('crawl.xhs.body_start', n=total))
        self.mark_position(url_total=total, url_index=start_index, done=have)

        unproven = False
        for idx, url in enumerate(links, start=1):
            if idx <= start_index:
                continue
            # Per-link progress, like the comment walk: which note is in flight, and out of how many.
            logger.info(t('crawl.xhs.body_processing', i=idx, total=total, url=url))
            try:
                detail = self._read_note(url)
            except Exception as e:
                # One unopenable note costs its row, not the walk; ``_scrape_note`` names a dead
                # note itself, this catches whatever escapes it.
                logger.error(t('crawl.xhs.note_error', err=e), exc_info=True)
                detail = None
            if detail:
                self._emit_note(detail)
            else:
                # A link that produced no row is not proof: it leaves a hole at its position.
                unproven = True
            # The cursor moves with the note ONLY while no hole has appeared; past the first failed
            # link ``url_index`` stays pinned (``done`` keeps advancing) so 继续 re-fetches it
            # rather than silently skipping a link that failed.
            if unproven:
                self.mark_position(done=self.collected())
            else:
                self.mark_position(url_index=idx, done=self.collected())

        logger.info(t('crawl.xhs.finished', n=self.collected()))
        return self.results()

    def _mounted_cards(self) -> list:
        return self.driver.find_elements(By.CSS_SELECTOR, self.CARD_SELECTOR)

    def _window_key(self) -> tuple:
        """The ids currently on screen — the only motion signal a recycled grid gives.

        Selenium wrapper objects are rebuilt on every query, so ``id(element)`` would always look
        changed and the walk would never notice an exhausted list; the 笔记IDs are what actually
        identify the content, and they turn over while the node count holds flat.
        """
        keys = []
        for card in self._mounted_cards():
            link = self._card_link(card)
            keys.append(note_id(link) or link)
        return tuple(keys)

    def _card_row(self, card, seen: set) -> dict | None:
        """Read one mounted card once into a card-only row, dropping anything already collected.

        帖子标题 mode never opens the note; the detail read is 帖子正文's own job. A card already in
        ``seen`` is skipped, so re-reading a mounted card that came back with a fresh ``xsec_token``
        costs nothing. Returns ``None`` for a card with no link or an already-seen note; ``walk_feed``
        counts those as refused and moves on.
        """
        link = self._card_link(card)
        if not link:
            return None
        # Dedupe on the session-independent 笔记ID, not the tokenised link: the grid re-promotes the
        # same note with a fresh token, so keying on the link would re-read it.
        key = note_id(link) or link
        if key in seen:
            return None
        try:
            item = self._scrape_card(card, link)
        except Exception as e:
            # One unreadable card costs its row, not the crawl. A card that threw before
            # ``seen.add`` is left OUT of ``seen``, so a later round (the grid re-promotes it)
            # can still recover it — 不漏采 over a transient failure.
            logger.error(t('crawl.xhs.note_error', err=e), exc_info=True)
            return None
        seen.add(key)
        return item

    def _emit_note(self, row: dict) -> bool:
        """The sink :func:`walk_feed` feeds each built row through — and the per-note console line.

        Dedupe happens here, not in :meth:`_card_row`: ``walk_feed`` calls ``emit`` itself, so calling
        it inside the scrape would file every note twice. The store answers whether the row was kept,
        which is what the “采到一篇” line reports.
        """
        kept = self.emit(row)
        if kept:
            title_preview = row['标题'][:30] if row['标题'] else t('crawl.xhs.untitled')
            # Console progress: how many notes are stored so far.
            logger.info(t('crawl.xhs.note_ok', title=title_preview, n=self.collected()))
        else:
            logger.debug(t('crawl.xhs.note_dup', url=row['笔记链接']))
        return kept

    # ─── card harvest (interleaved with the scroll) ──────────────────

    def _card_count(self) -> int:
        return len(self.driver.find_elements(By.CSS_SELECTOR, self.CARD_SELECTOR))

    def _card_link(self, card) -> str:
        for sel in self.LINK_SELECTORS:
            try:
                href = card.find_element(By.CSS_SELECTOR, sel).get_attribute('href')
            except Exception:
                continue
            if href:
                return urljoin(f'https://{self.domain}', href)
        return ''

    def _scrape_card(self, card, link: str) -> dict:
        likes = self._text_of(card, '.like-wrapper .count')
        return {
            '笔记链接': link,
            '笔记ID': note_id(link),
            '标题': self._text_of(card, '.footer .title') or self._text_of(card, '.title'),
            '作者': self._text_of(card, '.author .name') or self._text_of(card, '.name'),
            # An unrendered counter is blank, never 0: the page printed no number.
            '点赞数': parse_count(likes) if has_count(likes) else '',
        }

    def _collected_ids(self) -> set:
        """The 笔记IDs this crawl already holds, read off its stored rows.

        A resumed run is seeded with everything the node already stored, so the rows ARE the skip-set.
        The cursor carries only the card index (position); ids used to ride in it as a ``links`` list,
        which is §6 U5's permanent silent-skip-on-resume — the same fix paid for on xiaohongshu's own
        navigation and on wechat/youtube's cursors.
        """
        return {str(row.get('笔记ID')) for row in self.results() if row.get('笔记ID')}

    # ─── note detail ─────────────────────────────────────────────────

    def _read_note(self, url: str) -> dict | None:
        """Scrape one note in the current tab.

        A human does not open forty notes back to back. The pause sits here, on the one path that
        opens a note (a single open after a 停止/resume pays nothing), and it is the page-interval
        knob — 小红书 watches the rate at which pages are opened, not only how their panels scroll.
        """
        opened = self._notes_opened
        if opened:
            pacing.between_pages()
        self._notes_opened = opened + 1
        logger.info(t('crawl.xhs.detail_visit', url=url))
        return self._scrape_note(url)

    def _scrape_note(self, url: str) -> dict | None:
        # Same reason as the search page: this navigation is where a note row is paid
        # for, and a driver that cannot settle used to abort the whole crawl with a
        # stack trace rather than lose the one row. But judge=False: a note whose
        # xsec_token has aged (or was stripped) answers 安全验证, and that is THIS link
        # dead, not the session refused. Latching risk_blocked off one bad token would
        # stop the harvest and turn a run into a resume (U55's shape) — the grid re-checks
        # the session on its own, so a single walled detail is read with the *non-latching*
        # verdict and named dead, while the crawl keeps collecting the rest.
        #
        # The navigation asks for the site's own web-feed spelling (``xsec_source=pc_feed``)
        # when the link names no source; an existing source (``pc_search``, ``pc_user``) is kept
        # as issued. The row keeps the link it was given, so identity never moves.
        target = with_feed_source(url)
        self.open(target, judge=False)
        if self.verdict(target) != 'ok':
            logger.info(t('crawl.xhs.deadNote', url=url))
            return None
        try:
            WebDriverWait(self.driver, pacing.wait(self.NOTE_WAIT * 6)).until(
                ec.presence_of_element_located((By.CSS_SELECTOR, '.title, #detail-title'))
            )
            logger.info(t('crawl.xhs.detail_ready'))
        except TimeoutException:
            # Re-read after the wait: a session that died mid-load shows a wall only now.
            if self.verdict(target) != 'ok':
                logger.info(t('crawl.xhs.deadNote', url=url))
                return None
            logger.warning(t('crawl.xhs.detail_timeout'))
            return None

        title = self._wait_for_text('#detail-title, .note-content .title, .title')
        if not title:
            logger.debug(t('crawl.debug.title_missing'))
        content = self._wait_for_text('#detail-desc .note-text, .desc .note-text, #detail-desc')
        logger.info(t('crawl.xhs.content_len', n=len(content)))

        author = self._wait_for_text('.author-container .name, .author-wrapper .name, .username')
        if not author:
            logger.debug(t('crawl.debug.author_missing'))
        logger.info(t('crawl.xhs.author', author=author))

        raw_time = self._text_of(self.driver, '.date')
        publish_time, region = self._split_date_location(raw_time)
        logger.info(t('crawl.xhs.pub_time', time=publish_time))

        # The engage bar is the note's own counters; a bare .like-wrapper also
        # matches every comment's like button, which used to report '1'.
        like_count = self._engage_count('like-wrapper')
        collect_count = self._engage_count('collect-wrapper')
        comment_count = self._engage_count('chat-wrapper')
        logger.info(t('crawl.xhs.metrics', likes=like_count, favs=collect_count, comments=comment_count))

        # 类型 and 图片链接 come from the note's own media box, one scoped read: the
        # video/picture distinction is the container's `data-type`, not a guess from
        # the address, and a video note's poster is the player's cover — not a post
        # picture — so both picture columns stay empty for it.
        is_video, pictures = self._note_media()
        logger.info(
            t(
                'crawl.xhs.media',
                kind=t('crawl.xhs.mediaVideo') if is_video else t('crawl.xhs.mediaNormal'),
                n=len(pictures),
            )
        )

        return {
            '笔记链接': url,
            '笔记ID': note_id(url),
            '标题': title,
            '类型': media.kinds(
                text=media.words_in(content),
                emoji=media.emoji_in(content) or self._note_has_emoji(),
                images=bool(pictures),
                video=is_video,
            ),
            '正文': content,
            '作者': author,
            '作者链接': self._first_href('.author-container a, .author-wrapper a'),
            '发布时间': publish_time,
            '发布地区': region,
            '点赞数': like_count,
            '收藏数': collect_count,
            '评论数': comment_count,
            '图片数': len(pictures),
            '图片链接': ' | '.join(pictures),
            '话题': ' | '.join(self._topics(content)),
        }

    def _note_media(self) -> tuple[bool, list[str]]:
        """(is_video, picture urls) of one note, read from its own media box.

        Measured 2026-12-12, one note of each kind: ``#noteContainer`` carries
        ``data-type="normal"`` on a 图文 note and ``data-type="video"`` on a video
        one, and the video note's box holds a ``<video>`` where the picture note
        holds a swiper. The ``<video>`` is the second answer in case the attribute
        goes away; it is scoped to the same box because a document-wide ``video``
        would pick up an unrelated player.

        A picture note's swiper mounts each image twice — a real slide plus its
        ``swiper-slide-duplicate`` clone — so counting ``img`` nodes reports twice
        the pictures (the measured 2-picture note carried four). The clone repeats
        the source slide's ``data-swiper-slide-index``, which is the site's own
        position, so one URL per unique index is the picture list and its length is
        ``图片数``. A video note has no post pictures at all: its poster is the
        player's cover, so returning none keeps that cover out of both columns.
        """
        node = self._element_or_none(self.NOTE_CONTAINER)
        kind = (node.get_attribute('data-type') or '').strip().lower() if node is not None else ''
        if kind == 'video' or self.driver.find_elements(By.CSS_SELECTOR, self.NOTE_VIDEOS):
            return True, []
        return False, self._note_pictures()

    def _note_pictures(self) -> list[str]:
        """The note's picture URLs, one per slide, in the slider's own order."""
        urls: list[str] = []
        seen_indexes: set[str] = set()
        slides = self.driver.find_elements(By.CSS_SELECTOR, self.NOTE_SLIDES)
        for slide in slides:
            index = (slide.get_attribute('data-swiper-slide-index') or '').strip()
            if index in seen_indexes:
                continue
            seen_indexes.add(index)
            src = self._slide_picture(slide)
            if src and src not in urls:
                urls.append(src)
        if slides:
            return urls
        # A page whose slider markup changed still answers with its image nodes, and
        # a duplicate URL is dropped: an exact repeat is the same picture, not two.
        for img in self.driver.find_elements(By.CSS_SELECTOR, self.NOTE_IMAGES):
            src = (img.get_attribute('src') or '').strip()
            if src and not src.startswith('data:') and src not in urls:
                urls.append(src)
        return urls

    @staticmethod
    def _slide_picture(slide) -> str:
        """The URL one swiper slide renders — its ``img``, else its background style."""
        try:
            src = (slide.find_element(By.CSS_SELECTOR, 'img').get_attribute('src') or '').strip()
        except Exception:
            src = ''
        if not src:
            style = slide.get_attribute('style') or ''
            found = re.search(r'url\("?([^")]+)"?\)', style)
            src = found.group(1).strip() if found else ''
        return '' if src.startswith('data:') else src

    def _note_has_emoji(self) -> bool:
        """Whether the note's own description rendered an emoji picture.

        Measured 2026-12-12: 小红书 prints an emoji as ``img.note-content-emoji``
        inside the description, and ``innerText`` skips an image's alt — so the
        body text cannot answer this on its own. Scoped to the description because
        comments carry the same class. The bracket form (``[完啦R]``) is read from
        the text by :func:`crawlers.engine.media.emoji_in`.
        """
        return bool(self.driver.find_elements(By.CSS_SELECTOR, self.NOTE_EMOJI))

    def _wait_for_text(self, selector: str, polls: int = 6) -> str:
        """Poll a field until it has text — the note body hydrates piecewise.

        The author name in particular renders after the title, so reading it
        once right after the title appeared used to return ''. Poll-counted
        rather than clock-based, so a fake driver costs nothing.
        """
        text = self._text_of(self.driver, selector)
        for _ in range(max(0, polls - 1)):
            if text:
                break
            pacing.wait_nap(0.2)
            text = self._text_of(self.driver, selector)
        return text

    def _engage_count(self, wrapper: str) -> int:
        """One number out of the note's own engage bar.

        Scoped from the tightest container outwards: ``.like-wrapper .count``
        on its own also matches every comment's like button, and reading the
        first of those reported a comment's '1' as the note's like count.
        """
        for scope in ('.engage-bar .buttons .left', '.engage-bar', '.interactions'):
            try:
                roots = self.driver.find_elements(By.CSS_SELECTOR, scope)
            except NoSuchElementException:
                roots = []
            for root in roots:
                text = self._text_of(root, f'.{wrapper} .count')
                if text:
                    return parse_count(text)
        return self._count_in(f'.{wrapper} .count')

    def _count_in(self, selector: str) -> int:
        try:
            els = self.driver.find_elements(By.CSS_SELECTOR, selector)
        except NoSuchElementException:
            return 0
        for el in els:
            text = self._node_text(el)
            if text:
                return parse_count(text)
        return 0

    def _first_href(self, selector: str) -> str:
        try:
            els = self.driver.find_elements(By.CSS_SELECTOR, selector)
        except NoSuchElementException:
            return ''
        for el in els:
            href = el.get_attribute('href') or ''
            if href:
                return href
        return ''

    @staticmethod
    def _split_date_location(raw: str) -> tuple[str, str]:
        """'09-10 辽宁' → ('09-10', '辽宁'); '编辑于 3天前 海南' likewise.

        The site appends the IP region to the same node, which used to land in
        the date column and made every downstream time filter useless.

        The date half is then resolved through ``times.absolute``: this node's own examples
        are a year-less date and a relative word, and a relative word in 发布时间 makes the
        note invisible to a time series. What comes back unchanged is what the resolver does
        not positively recognise — including the year-less '09-10', whose year is not
        recoverable without guessing.
        """
        text = (raw or '').strip()
        if not text:
            return '', ''
        m = re.search(r'((?:编辑于\s*)?(?:\d{4}-)?\d{1,2}-\d{1,2}|\d+\s*(?:分钟|小时|天)前|昨天|今天)', text)
        if not m:
            return times.absolute(text), ''
        publish = times.absolute(m.group(1).strip())
        region = text[m.end() :].strip()
        return publish, region

    @staticmethod
    def _topics(content: str) -> list:
        """'#tag' tokens of the note body, in order, without the leading #."""
        return list(dict.fromkeys(re.findall(r'#([^#\s\[\]]{1,40})', content or '')))

    def get_detail(self, url: str) -> dict | None:
        return self._scrape_note(url)
