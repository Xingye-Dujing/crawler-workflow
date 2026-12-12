"""Xiaohongshu's navigations, and what a driver that never settles has to do.

Measured failure, twice in one hour on the same tier and the same file
(``tests/live_site/test_live_xiaohongshu.py``): the crawl came back red with
``TimeoutException: Timed out receiving message from renderer: -0.001`` raised out of a
bare ``self.driver.get(url)`` — the search page's first navigation, and once the note
page's. The message is the point: the document was still building, which is the exact
state this crawler already answers honestly with ``crawl.xhs.page_timeout`` (keep polling,
and zero cards is a legitimate outcome). It never got the chance, because the navigation
itself threw and took the node down with a driver stack trace.

The fix is to enter the page the way every other platform does — through
``Crawler.open``, which survives the timeout, dismisses the site's first-run dialog and
records the request. These tests hold that line with a fake driver, including the two
things ``open`` must not turn into: a slow page is not a wall, and a lost note is not a
failed crawl.
"""

import pytest
from selenium.common.exceptions import NoSuchElementException, TimeoutException

import crawlers.core.crawler as base_module
import crawlers.platforms.xiaohongshu.crawler as xhs_module
from crawlers.core.crawler import UNDER_TARGET, Crawler
from crawlers.platforms.xiaohongshu.crawler import XiaohongshuCrawler as Xhs
from crawlers.platforms.xiaohongshu.rows import with_feed_source
from i18n import t

pytestmark = pytest.mark.unit

SEARCH = 'https://www.xiaohongshu.com/search_result?keyword=%E4%B8%89%E4%BA%9A&type=51'
NOTE = 'https://www.xiaohongshu.com/explore/abcdef?xsec_token=xyz'
RENDERER_TIMEOUT = 'timeout: Timed out receiving message from renderer: -0.001'


class TestFeedSource:
    """``xsec_source`` is filled with the value the site's own web-feed links carry.

    Measured shape from the user's 复制链接: ``…?xsec_token=…&xsec_source=pc_feed``. A link
    without a source is not the same request to this site — it can be served the feed
    instead of the note — while a source the site issued for another entry point
    (``pc_search``, ``pc_user``) is part of the link and must come back untouched.
    """

    def test_a_link_with_no_source_gains_the_feed_source(self):
        assert (
            with_feed_source('https://www.xiaohongshu.com/explore/6ad81a29000000002c011778?xsec_token=ABEN')
            == 'https://www.xiaohongshu.com/explore/6ad81a29000000002c011778?xsec_token=ABEN&xsec_source=pc_feed'
        )

    def test_a_link_with_no_query_gains_a_query(self):
        assert (
            with_feed_source('https://www.xiaohongshu.com/explore/6ad81a29000000002c011778')
            == 'https://www.xiaohongshu.com/explore/6ad81a29000000002c011778?xsec_source=pc_feed'
        )

    def test_an_existing_source_is_kept_verbatim(self):
        link = 'https://www.xiaohongshu.com/search_result/6ad81a29?xsec_token=A&xsec_source=pc_search'
        assert with_feed_source(link) == link

    def test_an_empty_source_is_filled(self):
        assert (
            with_feed_source('https://www.xiaohongshu.com/explore/6ad81a29?xsec_token=A&xsec_source=')
            == 'https://www.xiaohongshu.com/explore/6ad81a29?xsec_token=A&xsec_source=pc_feed'
        )

    def test_a_fragment_survives(self):
        assert (
            with_feed_source('https://www.xiaohongshu.com/explore/6ad81a29#comments')
            == 'https://www.xiaohongshu.com/explore/6ad81a29?xsec_source=pc_feed#comments'
        )

    def test_a_signed_token_is_not_re_encoded(self):
        link = 'https://www.xiaohongshu.com/explore/6ad81a29?xsec_token=a%2Bb%3D%3D'
        assert with_feed_source(link).endswith('&xsec_source=pc_feed'), 'the token itself must be byte-identical'
        assert 'xsec_token=a%2Bb%3D%3D' in with_feed_source(link)

    def test_another_site_is_left_alone(self):
        link = 'https://xhslink.com/aBcDeF?xsec_source='
        assert with_feed_source(link) == link
        assert with_feed_source('') == ''


class _TextElement:
    """The one shape :meth:`Crawler._node_text` falls back to: an element with text."""

    def __init__(self, text):
        self.text = text


class SlowDriver:
    """A browser whose pages never finish loading, which is a real state on xhs.

    ``get`` raises the driver's own words and ``find_element`` keeps answering the way a
    building document does (``no such element``, not a crash), so nothing here pretends
    the page arrived. ``body_text`` is the refusal xhs serves INSTEAD of a slow grid:
    the search URL stays and the page becomes 安全验证 — measured 2026-09-25 on a
    session the site had stopped trusting mid-run.
    """

    def __init__(self, url=SEARCH, get_error=True, body_text=''):
        self.current_url = url
        self.visited = []
        self.get_error = get_error
        self.body_text = body_text

    def get(self, url):
        self.visited.append(url)
        # A renderer timeout means the document never swapped: the address bar keeps
        # showing whatever was there before. Re-modelling that is the whole point of
        # the stuck-on-new-tab case below — the real measured browser stayed on
        # ``chrome://new-tab-page`` while ``get`` was already throwing.
        if not self.get_error:
            self.current_url = url
        if self.get_error:
            raise TimeoutException(RENDERER_TIMEOUT)

    def find_element(self, by, selector):
        if selector == 'body':
            # A loaded page always has a body; empty text means "no refusal wording on screen".
            return _TextElement(self.body_text)
        if selector == '.title, #detail-title':
            # The note detail's own readiness probe: a page that finished loading (``get_error``
            # False) has its title, so the wait must return instead of polling out its window.
            return _TextElement('标题')
        raise NoSuchElementException(selector)

    def find_elements(self, by, selector):
        return []

    def execute_script(self, script, *args):
        # A real page answers innerText here, and a refusal page has to be able to hand
        # over ITS text: ``_node_text`` only falls back to ``element.text`` when the
        # script throws, so a script that returns nothing would show the wall
        # classifier a blank page and hide the very refusal this fake is built to prove.
        for arg in args:
            text = getattr(arg, 'text', None)
            if text:
                return text
        return ''

    def quit(self):
        pass


class _GridCard:
    """One search-grid card, in the shape ``_harvest_cards`` reads: a tokenised link, title, author, like."""

    def __init__(self, link, title='标题', author='作者', like='5'):
        self._kids = {
            'a.cover': _TextElement(''),  # present so ``.cover`` resolves; the href is on the child below
            '.footer .title': _TextElement(title),
            '.author .name': _TextElement(author),
            '.like-wrapper .count': _TextElement(like),
        }
        self._kids['a.cover'] = _LinkElement(link, title)
        self.link = link

    def find_element(self, by, selector):
        if selector in self._kids:
            return self._kids[selector]
        raise NoSuchElementException(selector)


class _LinkElement(_TextElement):
    """The ``a.cover`` anchor: has text AND an ``href`` (what ``_card_link`` reads)."""

    def __init__(self, href, text=''):
        super().__init__(text)
        self._href = href

    def get_attribute(self, name):
        return self._href if name == 'href' else ''


class GridDriver:
    """A xiaohongshu search grid that actually loads — the counterpart to SlowDriver.

    ``get`` settles (the page arrives), ``find_elements`` hands back the current cards, and ``execute_script``
    returns a node's text so ``_scrape_card`` reads real values. ``cards`` is mutable so a test can hand the
    same note back with a fresh token on the next scroll and watch whether dedupe catches it.
    """

    def __init__(self, cards=None, url=SEARCH):
        self.cards = list(cards or [])
        self.current_url = url
        self.visited = []

    def get(self, url):
        self.visited.append(url)
        self.current_url = url

    def find_element(self, by, selector):
        if selector == 'body':
            return _TextElement('')
        raise NoSuchElementException(selector)

    def find_elements(self, by, selector):
        if selector == Xhs.CARD_SELECTOR:
            return list(self.cards)
        return []

    def execute_script(self, script, *args):
        for arg in args:
            text = getattr(arg, 'text', None)
            if text:
                return text
        return ''

    def quit(self):
        pass


class RecoverDriver:
    """A cold-launch browser whose FIRST navigation never commits, then does.

    The measured ``spins forever until I press Enter`` shape, in BOTH its halves: the
    first ``get`` leaves the window parked on ``chrome://new-tab-page`` AND throws the
    renderer timeout — the document never swapped in, so nothing reached the site. The
    second ``get`` — the re-drive :meth:`Crawler.open` now issues — commits the search
    page without throwing, exactly what a manual Enter does. ``body_text`` after the
    commit is ordinary grid chrome, not a wall, so the crawl continues rather than
    latching a false 风控 off a page the browser wrote for itself.
    """

    def __init__(self, commit_after=1):
        self.current_url = 'chrome://new-tab-page/'
        self.visited = []
        self.commit_after = commit_after

    def get(self, url):
        self.visited.append(url)
        # A navigation that never committed keeps the address bar on the previous page
        # and raises the driver's own renderer timeout — the shape that used to fall
        # through to ``_plant``/``classify`` as if the site had refused.
        if len(self.visited) <= self.commit_after:
            raise TimeoutException(RENDERER_TIMEOUT)
        self.current_url = url

    def find_element(self, by, selector):
        if selector == 'body' and not self.current_url.startswith('chrome://'):
            return _TextElement('笔记 / 最热 / 最新')
        raise NoSuchElementException(selector)

    def find_elements(self, by, selector):
        return []

    def execute_script(self, script, *args):
        for arg in args:
            text = getattr(arg, 'text', None)
            if text:
                return text
        return ''

    def quit(self):
        pass


class _NoteDriver:
    """A browser for the note-detail seam: ``get`` commits the URL, ``body`` hands back its text.

    The detail page's identity is what the body says — a stripped/expired ``xsec_token`` swaps it
    for 安全验证, so the whole question Fix B asks (is this link dead, or the session?) is answered
    from the page text the classifier reads, without a real tab.
    """

    def __init__(self, url=NOTE, body=''):
        self.current_url = url
        self.body = body
        self.visited = []

    def get(self, url):
        self.visited.append(url)
        self.current_url = url

    def find_element(self, by, selector):
        if selector == 'body':
            return _TextElement(self.body)
        raise NoSuchElementException(selector)

    def find_elements(self, by, selector):
        return []

    def execute_script(self, script, *args):
        for arg in args:
            text = getattr(arg, 'text', None)
            if text:
                return text
        return ''

    def quit(self):
        pass


class _AttrElement:
    """An element whose only answer is its attributes (the note container's ``data-type``)."""

    def __init__(self, attrs):
        self.attrs = attrs

    def get_attribute(self, name):
        return self.attrs.get(name, '')


class _SrcElement:
    """An ``img``: ``src`` is the one attribute the reader asks for."""

    def __init__(self, src):
        self.src = src

    def get_attribute(self, name):
        return self.src if name == 'src' else ''


class _SlideElement:
    """One swiper slide: its own index, an ``img``, and sometimes only a background style."""

    def __init__(self, index, src='', style=''):
        self.index = str(index)
        self.src = src
        self.style = style

    def get_attribute(self, name):
        return {'data-swiper-slide-index': self.index, 'style': self.style}.get(name, '')

    def find_element(self, by, selector):
        if selector == 'img' and self.src:
            return _SrcElement(self.src)
        raise NoSuchElementException(selector)


class _NotePageDriver:
    """A note detail page with the media facts the 类型 column reads.

    Measured 2026-12-12 on one 图文 note and one video note: ``#noteContainer`` says
    ``data-type="normal"``/``"video"``, the picture note's swiper mounts every image twice
    (same ``data-swiper-slide-index`` on the clone), and an emoji is
    ``img.note-content-emoji`` inside the description. The texts answer the composite
    selectors ``_scrape_note`` polls, so a row is built without a real tab.
    """

    TEXTS = {
        '.title, #detail-title': '标题',
        '#detail-title, .note-content .title, .title': '标题',
        '#detail-desc .note-text, .desc .note-text, #detail-desc': '正文',
        '.author-container .name, .author-wrapper .name, .username': '作者',
        '.date': '09-10 辽宁',
    }

    def __init__(self, url=NOTE, note_type='normal', slides=(), pictures=(), emoji=0, video=False, body='正文'):
        self.current_url = url
        self.note_type = note_type
        self.slides = list(slides)
        self.pictures = list(pictures)
        self.emoji = emoji
        self.video = video
        self.body = body
        self.visited = []

    def get(self, url):
        self.visited.append(url)
        self.current_url = url

    def find_element(self, by, selector):
        if selector == 'body':
            return _TextElement('')
        if selector == Xhs.NOTE_CONTAINER:
            if self.note_type is None:
                raise NoSuchElementException(selector)
            return _AttrElement({'data-type': self.note_type})
        if selector in self.TEXTS:
            return _TextElement(self.body if 'detail-desc' in selector else self.TEXTS[selector])
        raise NoSuchElementException(selector)

    def find_elements(self, by, selector):
        if selector == Xhs.NOTE_VIDEOS:
            return [_SrcElement('')] if self.video else []
        if selector == Xhs.NOTE_SLIDES:
            return self.slides
        if selector == Xhs.NOTE_IMAGES:
            return [_SrcElement(src) for src in self.pictures]
        if selector == Xhs.NOTE_EMOJI:
            return [_SrcElement('')] * self.emoji
        return []

    def execute_script(self, script, *args):
        for arg in args:
            text = getattr(arg, 'text', None)
            if text:
                return text
        return ''

    def quit(self):
        pass


class _ReadyWait:
    """The detail page's readiness wait, answered at once (the row is the subject here)."""

    def __init__(self, _driver, _timeout):
        pass

    def until(self, _condition):
        return True


class RecyclingGridDriver:
    """A virtualised feed: a FLAT number of mounted cards whose identities rotate on scroll.

    This is what a real xiaohongshu search does (measured 2026-09-29: the count held at ~8
    while new 笔记ID scrolled in and old ones left the DOM). The point of the fake is that the
    mounted COUNT never grows, so a walk that pages on ``_card_count`` growth reads one screen
    and calls it the bottom — while a walk that pages on distinct-note growth keeps collecting.
    """

    def __init__(self, notes=None, page=8, url=SEARCH):
        self.notes = list(notes or [])
        self.page = page
        self.window_start = 0
        self.current_url = url
        self.visited = []
        self.max_mounted = 0

    def get(self, url):
        self.visited.append(url)
        self.current_url = url

    def advance(self):
        """One ``scroll_down``: the feed fetches the next batch, the DOM size holds steady."""
        if self.window_start + self.page < len(self.notes):
            self.window_start += self.page

    def find_element(self, by, selector):
        raise NoSuchElementException(selector)

    def find_elements(self, by, selector):
        if selector == Xhs.CARD_SELECTOR:
            window = self.notes[self.window_start : self.window_start + self.page]
            self.max_mounted = max(self.max_mounted, len(window))
            return [_GridCard(u) for u in window]
        return []

    def execute_script(self, script, *args):
        for arg in args:
            text = getattr(arg, 'text', None)
            if text:
                return text
        return ''

    def quit(self):
        pass


@pytest.fixture
def make_crawler(monkeypatch):
    """Build a real :class:`Xhs` over a fake driver, with every wait instant."""
    monkeypatch.setattr(base_module.time, 'sleep', lambda s: None)

    def _make(driver_cls=SlowDriver, **driver_attrs):
        driver = driver_cls(**driver_attrs)

        def fake_create(self, *args, **kwargs):
            self.driver = driver

        monkeypatch.setattr(Crawler, '_create_driver', fake_create)
        crawler = Xhs(headless=True)
        return crawler, driver

    return _make


@pytest.fixture
def make_grid(monkeypatch):
    """A real :class:`Xhs` over a settling, card-yielding grid driver (the success path)."""
    monkeypatch.setattr(base_module.time, 'sleep', lambda s: None)

    def _make(cards=None):
        driver = GridDriver(cards)

        def fake_create(self, *args, **kwargs):
            self.driver = driver

        monkeypatch.setattr(Crawler, '_create_driver', fake_create)
        crawler = Xhs(headless=True)
        # 帖子标题 mode never opens the note; the seam under test is the card dedupe + cursor.
        return crawler

    return _make


class TestSearchNavigation:
    def test_a_renderer_timeout_is_the_pages_own_answer_not_a_crash(self, make_crawler, caplog):
        crawler, _driver = make_crawler()
        with caplog.at_level('INFO'):
            rows = crawler.search('三亚', target_count=3)
        assert rows == [], 'a page that never settled cannot have produced notes'
        assert t('crawl.xhs.page_timeout') in [r.getMessage() for r in caplog.records], (
            'the crawl must say the page did not answer, in its own words'
        )

    def test_the_navigation_that_threw_is_still_paid_for(self, make_crawler):
        # ``requests`` is the cost ledger a mode's promise is tested against, and the
        # request reached the site — dropping it here would let a crawl look cheaper
        # than it was.
        crawler, driver = make_crawler()
        crawler.search('三亚', target_count=1)
        assert crawler.requests == driver.visited
        assert crawler.requests and '/search_result?keyword=' in crawler.requests[0]

    def test_a_slow_page_is_not_reported_as_a_dead_cookie(self, make_crawler):
        # The whole reason ``open`` judges only a persisted refusal: a search grid that
        # has not rendered is an empty document, not a login form, and the second verdict
        # would send the user off to re-save a session that works.
        crawler, _driver = make_crawler()
        crawler.search('三亚', target_count=1)
        assert crawler.login_wall is False


class TestRiskControlStopsTheCrawl:
    """xhs walls a replayed session with a 风控 page, not a login redirect (docs red line).

    That refusal set ``risk_blocked`` but the search gate only tested ``check_login_wall``
    (verdict == 'login'), so the crawl fell through, scrolled a zero-card grid, and filed an
    empty table behind a ``page_timeout`` line — a silent "found nothing" that read as a
    finished crawl for a keyword that plainly has notes. The gate now stops on any refusal,
    the same rule zhihu and douyin already enforce.
    """

    def test_a_risk_control_answer_stops_the_walk_and_names_itself(self, make_crawler, caplog):
        crawler, _driver = make_crawler(body_text='安全验证，请完成验证后继续浏览')
        with caplog.at_level('INFO'):
            rows = crawler.search('三亚', target_count=3)
        assert rows == [], 'a refused page has no notes to file'
        assert crawler.risk_blocked is True, 'the refusal must be named as risk control, not swallowed'
        assert crawler.login_wall is False, 'a flagged session is not a dead cookie — the fix is to wait'
        messages = [r.getMessage() for r in caplog.records]
        assert t('crawl.xhs.page_timeout') not in messages, (
            'a named refusal must return at the gate, not fall through to the timeout-and-scroll '
            'path that produced the silent empty table'
        )

    def test_a_browser_that_never_left_its_own_page_is_a_named_refusal(self, make_crawler, caplog):
        """The 2026-09-25 visible-window shape: ``get`` threw mid-navigation and the
        address bar still reads chrome://new-tab-page — the site was never reached, so
        'ok' there would file an empty grid as a result. The internal page now classifies
        as a refusal the search gate stops on.
        """
        crawler, driver = make_crawler(url='chrome://new-tab-page/')
        crawler.search('三亚', target_count=3)
        assert crawler.risk_blocked is True, 'a browser parked on its own page never arrived'
        assert crawler.login_wall is False, 'nothing asked for a login; the user must not be sent to re-save a cookie'
        # The re-drive is BOUNDED: exactly ``NAV_RETRY`` extra attempts, no more. A loop
        # that kept driving while parked (``while not arrived``) would pass the two
        # assertions above just as happily and burn a browser on a dead session forever.
        assert len(driver.visited) == Crawler.NAV_RETRY + 1, 'the retry must stop at its bound, not spin'

    def test_the_parked_page_is_redriven_before_it_is_called_a_wall(self, make_crawler):
        """A first navigation that never committed is a launch hiccup, not 风控.

        The user's window: it opened on an empty spinning address bar (browser still on
        ``chrome://new-tab-page``) and only a manual Enter took it to the page. Reading
        that parked tab as a refusal filed a keyword that plainly has notes behind a false
        风控 line. :meth:`Crawler.open` now re-drives the URL while the browser is on its
        own page, so the committed grid is crawled and no refusal is latched. The commit
        is placed on the LAST allowed re-drive (``commit_after=NAV_RETRY``) so this cell
        fails if the bound is ever lowered below what the measurement supports.
        """
        crawler, driver = make_crawler(driver_cls=RecoverDriver, commit_after=Crawler.NAV_RETRY)
        crawler.search('三亚', target_count=3)
        assert crawler.risk_blocked is False, 'a navigation that committed on the redrive was never refused'
        assert crawler.login_wall is False, 'nothing asked for a login'
        assert crawler.navigation_settled is True, 'the re-drive committed, so the page is not "slow" either'
        assert len(driver.visited) == Crawler.NAV_RETRY + 1, 'exactly the bound of re-drives, no more'
        assert not driver.current_url.startswith('chrome://'), 'the browser reached the site before being judged'


class TestDeadNoteDetail:
    """A note behind 安全验证 is THIS link dead, not the session refused (U55's shape).

    The step-0 probe caught the old behavior: an expired/absent ``xsec_token`` swapped the detail
    page for 安全验证, the crawler scraped it as a blank row (正文 0) whose 标题 was literally the wall
    word, AND the session-wide ``open`` judged it a 风控 and latched ``risk_blocked`` — so one stale
    token could stop the harvest. The fix reads the note with the non-latching :meth:`verdict`, names
    it dead, and keeps the grid card row while the crawl goes on.
    """

    def test_a_walled_note_is_named_dead_and_does_not_abort_the_session(self, make_crawler, caplog):
        crawler, _d = make_crawler(driver_cls=_NoteDriver, url=NOTE, body='安全验证，请完成验证后继续')
        with caplog.at_level('INFO'):
            detail = crawler._scrape_note(NOTE)
        assert detail is None, 'a note behind 安全验证 must not become a blank row'
        assert crawler.risk_blocked is False, (
            'one walled note is not the session refused — the crawl must keep collecting'
        )
        assert crawler.login_wall is False, 'a per-note wall is not a dead cookie either'
        assert t('crawl.xhs.deadNote', url=NOTE) in [r.getMessage() for r in caplog.records], (
            'the dead note must be named, not silently dropped'
        )

    def test_a_healthy_note_is_not_named_dead(self, make_crawler, caplog):
        # No refusal wording on screen → the non-latching guard passes it through (it may still
        # time out in this fake, but it must not be skipped as a *walled* note).
        crawler, _d = make_crawler(driver_cls=_NoteDriver, url=NOTE, body='三亚 五天四晚 攻略 全文')
        with caplog.at_level('INFO'):
            crawler._scrape_note(NOTE)
        assert t('crawl.xhs.deadNote', url=NOTE) not in [r.getMessage() for r in caplog.records], (
            'a note with no refusal on screen must not be skipped as dead'
        )


class TestNoteMedia:
    """帖子正文's 类型/图片数/图片链接 are the note's own media facts.

    Measured 2026-12-12 on one 图文 note and one video note: the note container says
    ``data-type="normal"``/``"video"``, the picture note's swiper mounts each image twice
    (a real slide plus a clone repeating ``data-swiper-slide-index``), and a caption's
    emoji is ``img.note-content-emoji`` inside the description — which ``innerText``
    cannot carry. A video note has no post pictures: its poster is the player's cover,
    so both picture columns stay empty.
    """

    def _row(self, make_crawler, monkeypatch, **attrs):
        monkeypatch.setattr(xhs_module, 'WebDriverWait', _ReadyWait)
        crawler, _driver = make_crawler(driver_cls=_NotePageDriver, **attrs)
        row = crawler._scrape_note(NOTE)
        assert row is not None, 'premise: a healthy note must produce a row'
        return row

    def test_a_picture_note_names_its_pictures_once_regardless_of_swiper_clones(self, make_crawler, monkeypatch):
        slides = [
            _SlideElement(0, src='https://sns-img/1.jpg'),
            _SlideElement(0, src='https://sns-img/1.jpg'),  # the swiper clone of slide 0
            _SlideElement(1, src='https://sns-img/2.jpg'),
            _SlideElement(1, src='https://sns-img/2.jpg'),  # its clone
        ]
        row = self._row(make_crawler, monkeypatch, slides=slides, body='三亚 五天四晚 攻略')
        assert row['类型'] == '文本 | 图片'
        assert row['图片数'] == 2, 'a cloned slide is the same picture, not a second one'
        assert row['图片链接'] == 'https://sns-img/1.jpg | https://sns-img/2.jpg', 'the slider order is the site order'

    def test_a_video_note_keeps_its_poster_out_of_both_picture_columns(self, make_crawler, monkeypatch):
        row = self._row(make_crawler, monkeypatch, note_type='video', video=True, body='海边的日落')
        assert row['类型'] == '文本 | 视频'
        assert row['图片数'] == 0 and row['图片链接'] == '', 'the video poster is not a post picture'

    def test_the_player_is_the_second_answer_when_the_container_loses_its_type(self, make_crawler, monkeypatch):
        row = self._row(make_crawler, monkeypatch, note_type=None, video=True, body='海边的日落')
        assert '视频' in row['类型'], 'a <video> in the media box still says video'

    def test_an_emoji_only_note_is_emoji_and_not_text(self, make_crawler, monkeypatch):
        row = self._row(make_crawler, monkeypatch, body='', emoji=2)
        assert row['类型'] == '表情', 'emoji pictures are the whole post, so it is not a text post'

    def test_a_caption_beside_an_emoji_is_text_and_emoji(self, make_crawler, monkeypatch):
        row = self._row(make_crawler, monkeypatch, body='好喜欢[完啦R]')
        assert row['类型'] == '文本 | 表情'

    def test_the_emoji_picture_is_seen_when_the_text_cannot_carry_it(self, make_crawler, monkeypatch):
        row = self._row(make_crawler, monkeypatch, body='今天很开心', emoji=1)
        assert row['类型'] == '文本 | 表情', 'an img.note-content-emoji is invisible to innerText'

    def test_a_slide_that_renders_its_picture_as_a_background_is_still_a_picture(self, make_crawler, monkeypatch):
        slides = [_SlideElement(0, style='background-image: url("https://sns-img/3.jpg")')]
        row = self._row(make_crawler, monkeypatch, slides=slides)
        assert row['图片链接'] == 'https://sns-img/3.jpg'

    def test_a_page_without_slides_falls_back_to_its_image_nodes(self, make_crawler, monkeypatch):
        row = self._row(make_crawler, monkeypatch, pictures=['https://sns-img/4.jpg', 'https://sns-img/4.jpg'])
        assert row['图片数'] == 1, 'an exact repeat is the same picture'
        assert row['类型'] == '文本 | 图片'


class TestVirtualisedFeed:
    """The search walk must page on 笔记ID growth, not the mounted card count (U3/U59).

    A real xiaohongshu grid recycles: the DOM holds ~8 cards and scrolling swaps which
    notes they are. A walk keyed on ``_card_count`` growth reads one screen, sees the count
    flat, and calls it the bottom — the silent under-collect (and the DOM-index skip meant
    it then read NOTHING). These pin the opposite: a flat-count feed that keeps handing new
    ids is harvested well past its first screen, and one that keeps handing the SAME ids
    stops without re-emitting a note.
    """

    def _crawler(self, make_crawler, monkeypatch, notes, page=8):
        monkeypatch.setattr('crawlers.engine.pacing.time.sleep', lambda s: None)
        crawler, driver = make_crawler(driver_cls=RecyclingGridDriver, notes=notes, page=page)
        # ``scroll_down`` drives the fake's window; the detail read and the politeness beat
        # are not this seam — the grid recycle + ``seen`` dedupe is the unit under test.
        crawler.scroll_down = lambda **k: driver.advance()
        crawler._polite_pause = lambda *a, **k: None
        return crawler, driver

    def test_a_recycling_grid_is_walked_past_its_first_screen(self, make_crawler, monkeypatch):
        notes = [f'https://www.xiaohongshu.com/explore/{i:020x}?xsec_token=T' for i in range(1, 30)]
        crawler, driver = self._crawler(make_crawler, monkeypatch, notes, page=8)
        rows = crawler.search('三亚', target_count=20)
        assert len(rows) >= 20, f'a flat-count feed was walked by card count again: only {len(rows)}'
        assert driver.max_mounted == 8, (
            'the feed never mounted past one screen — the walk could not have counted growth'
        )
        ids = [r['笔记ID'] for r in rows]
        assert len(ids) == len(set(ids)), 'a recycling feed must not emit the same note twice'

    def test_a_grid_that_repeats_the_same_notes_stops_without_overcollecting(self, make_crawler, monkeypatch):
        notes = [f'https://www.xiaohongshu.com/explore/{i:020x}?xsec_token=T' for i in range(1, 6)]
        crawler, _driver = self._crawler(make_crawler, monkeypatch, notes, page=8)
        rows = crawler.search('三亚', target_count=50)
        ids = [r['笔记ID'] for r in rows]
        assert ids and len(ids) == len(set(ids)), 'each distinct note once, no more'
        assert len(rows) < 50, 'the walk must stop when scrolling stops bringing new notes'


class TestUnderTargetWiring:
    """§6 U1 migration: xiaohongshu's grid publishes no total and no end marker, so a walk that
    stopped growing below the ask must be CONVICTED (``end_reason == UNDER_TARGET``) rather than
    left ``None`` — which the executor lets settle clean (the not-yet-migrated behaviour this
    migrates away from). But a run the user STOPPED, or one a wall/风控 answered, is settled
    upstream and must NOT be filed ``UNDER_TARGET`` here: that would report “采得不足” over
    “你按了停止” or 风控, the exact mislabels the plan forbids.
    """

    def _short_feed(self, make_crawler, monkeypatch, notes, page=8):
        monkeypatch.setattr('crawlers.engine.pacing.time.sleep', lambda s: None)
        crawler, driver = make_crawler(driver_cls=RecyclingGridDriver, notes=notes, page=page)
        crawler.scroll_down = lambda **k: driver.advance()
        crawler._polite_pause = lambda *a, **k: None
        return crawler

    def test_a_grid_short_of_target_with_no_attested_end_is_convicted(self, make_crawler, monkeypatch):
        notes = [f'https://www.xiaohongshu.com/explore/{i:020x}?xsec_token=T' for i in range(1, 6)]
        crawler = self._short_feed(make_crawler, monkeypatch, notes)
        rows = crawler.search('三亚', target_count=50)
        assert len(rows) < 50, 'premise: the feed came back short'
        assert crawler.end_reason == UNDER_TARGET, (
            f'a short xhs walk must name itself short, not settle clean: end_reason={crawler.end_reason!r}'
        )
        # The funnel is reported only from numbers the walk actually measured (U2), never invented zeros.
        assert {'scanned', 'kept', 'refused'} <= set(crawler.walk_counts), crawler.walk_counts

    def test_a_walk_that_fills_its_target_is_not_convicted(self, make_crawler, monkeypatch):
        notes = [f'https://www.xiaohongshu.com/explore/{i:020x}?xsec_token=T' for i in range(1, 30)]
        crawler = self._short_feed(make_crawler, monkeypatch, notes)
        rows = crawler.search('三亚', target_count=20)
        assert len(rows) >= 20, 'premise: the feed filled the ask'
        assert crawler.end_reason is None, 'a walk that met its target files no shortfall'

    def test_a_user_stop_is_not_reported_as_under_target(self, make_crawler, monkeypatch):
        notes = [f'https://www.xiaohongshu.com/explore/{i:020x}?xsec_token=T' for i in range(1, 6)]
        crawler = self._short_feed(make_crawler, monkeypatch, notes)
        crawler.may_stop = lambda: True
        crawler.search('三亚', target_count=50)
        assert crawler.end_reason is None, 'a 停止 cut short is its own bucket, never “采得不足”'

    def test_a_risk_block_is_not_reported_as_under_target(self, make_crawler, monkeypatch):
        notes = [f'https://www.xiaohongshu.com/explore/{i:020x}?xsec_token=T' for i in range(1, 6)]
        crawler = self._short_feed(make_crawler, monkeypatch, notes)
        crawler.risk_blocked = True
        crawler.search('三亚', target_count=50)
        assert crawler.end_reason is None, 'a 风控 short is named 风控 upstream, not double-convicted here'


class TestNoteNavigation:
    def test_a_note_that_never_arrives_costs_its_row_and_not_the_crawl(self, make_crawler, monkeypatch):
        crawler, _driver = make_crawler(get_error=False)

        class _Expired:
            def __init__(self, _driver, _timeout):
                pass

            def until(self, _condition):
                raise TimeoutException(RENDERER_TIMEOUT)

        monkeypatch.setattr('crawlers.platforms.xiaohongshu.crawler.WebDriverWait', _Expired)
        assert crawler._scrape_note(NOTE) is None
        assert crawler.requests == [NOTE + '&xsec_source=pc_feed'], (
            'the detail visit is one request, asked for with the web-feed source the site itself uses'
        )

    def test_an_existing_xsec_source_is_kept_verbatim(self, make_crawler):
        crawler, _driver = make_crawler(get_error=False)
        link = NOTE + '&xsec_source=pc_search'
        crawler._scrape_note(link)
        assert crawler.requests == [link], 'a source the site issued is not ours to rewrite'


class TestResumeIdentityAndCursor:
    """§6 U5: the search cursor records POSITION, and the resume identity is 笔记ID, not the token link.

    The old code kept a ``links`` list in the cursor and keyed ``seen`` on the tokenised link. Two wrongs
    in one: a note re-promoted with a fresh token was treated as new and re-paid (the token is not the
    identity), and one failed note's link in the cursor meant it was silently skipped on every LATER
    resume — a permanent under-collect with no way back but 重新采集. The fix seeds ``seen`` from the
    stored rows' 笔记ID and keeps the cursor to the card index only.
    """

    ID_A = 'a' * 18
    ID_B = 'b' * 18

    @classmethod
    def _link(cls, note_id, token):
        return f'https://www.xiaohongshu.com/search_result/{note_id}?xsec_token={token}'

    def test_the_search_cursor_holds_position_only_never_a_link_list(self, make_grid):
        crawler = make_grid([_GridCard(self._link(self.ID_A, 't1')), _GridCard(self._link(self.ID_B, 't2'))])
        for card in crawler._mounted_cards():
            row = crawler._card_row(card, set())
            if row is not None:
                crawler._emit_note(row)
        assert crawler.collected() == 2, 'both notes were new and stored'
        position = crawler.position
        assert 'links' not in position, f'the cursor carries a link list again (U5 shape): {position}'
        smuggled = {k: v for k, v in position.items() if isinstance(v, (list, tuple, set))}
        assert not smuggled, f'the cursor stores content, not position (U5): {smuggled}'

    def test_a_repromoted_note_with_a_fresh_token_is_not_re_collected(self, make_grid):
        # The note the previous attempt stored, but handed back on this scroll with a DIFFERENT token.
        crawler = make_grid([])
        crawler.seed([{'笔记ID': self.ID_A, '笔记链接': self._link(self.ID_A, 'OLD'), '标题': 'A'}])
        seen = crawler._collected_ids()
        assert seen == {self.ID_A}, 'the resume skip-set is seeded from stored rows, not the cursor'
        crawler.driver.cards = [_GridCard(self._link(self.ID_A, 'NEW')), _GridCard(self._link(self.ID_B, 'NEW'))]
        for card in crawler._mounted_cards():
            row = crawler._card_row(card, seen)
            if row is not None:
                crawler._emit_note(row)
        ids = [row.get('笔记ID') for row in crawler.results()]
        assert ids.count(self.ID_A) == 1, f'A (new token) was re-collected — the token is not the identity: {ids}'
        assert self.ID_B in ids, 'a genuinely new note still gets collected'
        assert len(ids) == 2, f'expected the stored A plus new B, got {ids}'


class TestPostsTitlesIsCardOnly:
    """帖子标题 mode: keyword search harvests cards and never opens a note."""

    def test_search_never_opens_the_note(self, make_grid):
        link = 'https://www.xiaohongshu.com/explore/' + 'a' * 18 + '?xsec_token=T'
        crawler = make_grid([_GridCard(link, title='三亚攻略', author='某人', like='9')])
        crawler._scrape_note = lambda *a, **k: (_ for _ in ()).throw(AssertionError('帖子标题 must not open notes'))
        rows = crawler.search('三亚', target_count=1)
        assert rows == [{'笔记链接': link, '笔记ID': 'a' * 18, '标题': '三亚攻略', '作者': '某人', '点赞数': 9}], rows
        # only the search page was navigated; no note URL was opened
        assert all('/search_result?keyword=' in v for v in crawler.driver.visited), crawler.driver.visited
        assert not any('xsec_token' in v for v in crawler.driver.visited), crawler.driver.visited


class TestPostsBody:
    """帖子正文 mode: one note page per link, one body row out, no comment panel."""

    def _crawler(self, make_crawler, detail):
        crawler, _driver = make_crawler()
        opened = []

        def fake_get_detail(url):
            opened.append(url)
            return detail(url) if callable(detail) else detail

        crawler.get_detail = fake_get_detail
        return crawler, opened

    def test_one_row_per_link_and_no_comment_panel(self, make_crawler):
        crawler, opened = self._crawler(make_crawler, lambda url: {'笔记链接': url, '标题': 't', '正文': 'b'})
        links = ['https://www.xiaohongshu.com/explore/' + 'a' * 18, 'https://www.xiaohongshu.com/explore/' + 'b' * 18]
        rows = crawler.posts_body(urls=links)
        assert opened == links
        assert [r['笔记链接'] for r in rows] == links
        assert all('评论列表' not in r for r in rows)
        # position-only cursor, no link list (§6 U5); advanced past proven links
        pos = crawler.position
        assert pos['url_total'] == 2 and pos['url_index'] == 2 and pos['done'] == 2, pos
        assert not any(isinstance(v, (list, tuple, set)) for v in pos.values()), pos

    def test_a_dead_note_is_named_no_row_and_pins_the_cursor(self, make_crawler):
        def detail(url):
            return None if url.endswith('a' * 18) else {'笔记链接': url, '标题': 't'}

        crawler, opened = self._crawler(make_crawler, detail)
        links = ['https://www.xiaohongshu.com/explore/' + 'a' * 18, 'https://www.xiaohongshu.com/explore/' + 'b' * 18]
        rows = crawler.posts_body(urls=links)
        assert opened == links, 'a dead first link does not stop the walk'
        assert len(rows) == 1 and rows[0]['笔记链接'] == links[1]
        # a hole at the first link pins url_index before it; done keeps advancing
        assert crawler.position['url_index'] == 0, crawler.position
        assert crawler.position['done'] == 1, crawler.position

    def test_an_exception_from_one_note_costs_its_row_not_the_walk(self, make_crawler):
        crawler, _opened = self._crawler(make_crawler, lambda url: {'笔记链接': url})
        crawler.get_detail = lambda url: (_ for _ in ()).throw(RuntimeError('x'))
        links = ['https://www.xiaohongshu.com/explore/' + 'a' * 18]
        assert crawler.posts_body(urls=links) == []
        assert crawler.position['url_index'] == 0

    def test_resume_replays_from_the_first_hole_not_a_stored_link_list(self, make_crawler):
        crawler, opened = self._crawler(make_crawler, lambda url: {'笔记链接': url, '标题': 't'})
        links = ['https://www.xiaohongshu.com/explore/' + 'a' * 18, 'https://www.xiaohongshu.com/explore/' + 'b' * 18]
        crawler.posts_body(urls=links, resume={'url_total': 2, 'url_index': 1, 'done': 1})
        assert opened == [links[1]], 'a proven prefix link is not re-fetched'
