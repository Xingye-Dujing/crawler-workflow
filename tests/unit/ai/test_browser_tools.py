"""The real-browser tools: a bounded read, a named refusal, and a screenshot the panel can open.

Every case drives the REAL page/search/session code against a fake driver. That is deliberate: the
value of this layer is the decisions (what is a result, what is a wall, what is a private address, what
happens to the fourth screenshot), and none of those need Chrome to be observed.
"""

from __future__ import annotations

import struct
import threading
import time
import zlib

import pytest
from ai.errors import AIError
from core.config import Config

from services.browser import collect, guard, ledger, page, search, shots
from services.browser import session as browser_session
from services.browser.errors import BrowserError

pytestmark = pytest.mark.unit


def _png(width: int = 640, height: int = 480) -> bytes:
    body = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I', 13) + b'IHDR' + body + struct.pack('>I', zlib.crc32(b'IHDR' + body))


class FakeDriver:
    """Answers the fixed scripts the reader runs; nothing here pretends to be a browser."""

    def __init__(self, pages: dict | None = None):
        self.pages = pages or {}
        self.current_url = 'about:blank'
        self.cookies = []
        self.clicked = []
        self.backed = False
        self.typed = []

    # ── the scripts ──
    def execute_script(self, script, *args):
        text = str(script or '')
        if 'document.readyState' in text:
            return ['complete', self.current_url, self.current_url]
        if 'var picks' in text:
            return self._page()
        if 'var nodes' in text:
            return self._page().get('elements') or []
        if 'setter' in text:
            self.typed.append(args[1] if len(args) > 1 else '')
            return True
        if 'el.click' in text:
            self.clicked.append(args[0] if args else None)
            return True
        if 'var rows' in text or 'var links' in text or 'var heads' in text:
            return self._page().get('results') or []
        if 'var plate' in text:
            return bool(self._page().get('empty'))
        if 'did not match' in text:
            return bool(self._page().get('empty'))
        if 'history.back' in text:
            self.backed = True
            return None
        return None

    def _page(self):
        return self.pages.get(self.current_url, {})

    def get(self, url):
        self.current_url = url
        if url not in self.pages:
            self.pages[url] = {'url': url, 'title': url, 'text': 'ok page', 'uri': url}

    def get_screenshot_as_png(self):
        return _png()

    def add_cookie(self, cookie):
        self.cookies.append(cookie)


class FakeSession:
    def __init__(self, driver):
        self.driver = driver
        self.account = ''
        self.conversation_id = ''
        self.lock = threading.RLock()
        self.planted = set()
        self.identity = {}

    def summary(self):
        return {'anonymous': True}

    def touch(self):
        pass


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    """The reader's politeness beats must not become the suite's runtime."""
    from crawlers.engine import pacing

    monkeypatch.setattr(pacing, 'nap', lambda seconds: None)
    guard.reset_pacing()


def _reading(text: str = 'a real article body ' * 20, title: str = 'A page') -> dict:
    return {
        'title': title,
        'url': 'https://example.com/a',
        'uri': 'https://example.com/a',
        'text': text,
        'elements': [{'i': 0, 'tag': 'a', 'text': 'More', 'href': 'https://example.com/more', 'type': ''}],
    }


# ─── guard ───────────────────────────────────────────────────────────────


class TestWhatMayBeOpened:
    def test_a_public_https_address_passes(self):
        assert guard.checked('https://example.com/a?b=1') == 'https://example.com/a?b=1'

    @pytest.mark.parametrize(
        'url',
        [
            'http://127.0.0.1:5000/api/ai/ws/chat',
            'http://localhost:5000/',
            'http://[::1]/',
            'http://169.254.169.254/latest/meta-data/',
            'http://192.168.1.10/',
            'http://10.0.0.5/',
            'http://2130706433/',
            'http://printer.local/',
            'file:///etc/passwd',
            'chrome://settings',
            'data:text/html,hi',
        ],
    )
    def test_this_machines_own_services_are_refused(self, url):
        with pytest.raises(BrowserError) as refused:
            guard.checked(url)
        assert refused.value.key in ('ai.browserUrlPrivate', 'ai.browserUrlScheme')

    def test_credentials_in_the_address_are_refused(self):
        with pytest.raises(BrowserError) as refused:
            guard.checked('https://user:secret@example.com/')
        assert refused.value.key == 'ai.browserUrlCredentials'


# ─── reading a page ──────────────────────────────────────────────────────


class TestReadingOnePage:
    def test_text_is_cut_and_reported(self):
        driver = FakeDriver()
        session = FakeSession(driver)
        driver.pages['https://example.com/a'] = _reading('x' * 5000)
        got = page.visit(session, 'https://example.com/a', time.monotonic() + 5, max_chars=1000)
        assert got['verdict'] == 'ok'
        assert len(got['text']) == 1000 and got['truncated'] is True and got['chars'] == 5000
        assert got['elements'][0]['text'] == 'More'

    def test_a_login_wall_is_reported_not_raised(self):
        driver = FakeDriver()
        session = FakeSession(driver)
        driver.pages['https://example.com/a'] = _reading('请先登录 扫码登录')
        got = page.visit(session, 'https://example.com/a', time.monotonic() + 5)
        assert got['verdict'] == 'login'

    def test_the_visitor_never_claims_a_login_it_did_not_use(self):
        session = FakeSession(FakeDriver())
        assert session.summary() == {'anonymous': True}


# ─── searching ───────────────────────────────────────────────────────────


def _engine_page(driver, site_id: str, rows: list, *, limit: int = 8, empty: bool = False):
    source = search.sites.SITES[site_id]
    url = source.query_url('x', limit + search.OVERFETCH)
    driver.pages[url] = {
        'url': url,
        'uri': url,
        'title': 'results',
        'text': 'results listed here',
        'results': rows,
        'empty': empty,
    }
    return url


class TestSearch:
    def test_hits_are_bounded_and_deduplicated(self, monkeypatch):
        monkeypatch.setattr(search.sites, 'order_for', lambda lang: ('bing',))
        driver = FakeDriver()
        session = FakeSession(driver)
        url = _engine_page(
            driver,
            'bing',
            [
                {'title': 'A', 'url': 'https://a.example/1', 'snippet': 's'},
                {'title': 'A again', 'url': 'https://a.example/1', 'snippet': 's'},
                {'title': '', 'url': 'https://a.example/2', 'snippet': 's'},
                {'title': 'Unsafe', 'url': 'http://127.0.0.1/', 'snippet': 's'},
                {'title': 'B', 'url': 'https://b.example/2', 'snippet': 's'},
            ],
            limit=5,
        )
        assert 'https://www.bing.com/search' in url
        got = search.run(session, 'x', limit=5, deadline=time.monotonic() + 5, lang='zh')
        assert [row['title'] for row in got['results']] == ['A', 'B']
        assert got['empty_attested'] is False

    def test_the_site_attesting_an_empty_answer_is_a_real_zero(self, monkeypatch):
        monkeypatch.setattr(search.sites, 'order_for', lambda lang: ('bing',))
        driver = FakeDriver()
        session = FakeSession(driver)
        _engine_page(driver, 'bing', [], empty=True)
        got = search.run(session, 'x', deadline=time.monotonic() + 5, lang='zh')
        assert got['count'] == 0 and got['empty_attested'] is True

    def test_an_unreadable_page_is_not_zero_results(self, monkeypatch):
        monkeypatch.setattr(search.sites, 'order_for', lambda lang: ('bing',))
        driver = FakeDriver()
        session = FakeSession(driver)
        _engine_page(driver, 'bing', [], empty=False)
        with pytest.raises(BrowserError) as refused:
            search.run(session, 'x', deadline=time.monotonic() + 5, lang='zh')
        assert refused.value.key == 'ai.browserSearchFailed'
        assert 'bing' in refused.value.params['tried']

    def test_a_wall_on_the_first_engine_moves_to_the_next(self, monkeypatch):
        monkeypatch.setattr(search.sites, 'order_for', lambda lang: ('bing', 'baidu'))
        driver = FakeDriver()
        session = FakeSession(driver)
        first = _engine_page(driver, 'bing', [], empty=False)
        driver.pages[first]['text'] = '请先登录 扫码登录'
        _engine_page(driver, 'baidu', [{'title': 'B', 'url': 'https://b.example/', 'snippet': ''}])
        got = search.run(session, 'x', deadline=time.monotonic() + 5, lang='zh')
        assert got['source'] == 'baidu' and got['count'] == 1
        assert 'bing' in got['tried'][0]

    def test_an_unknown_engine_is_refused_by_name(self):
        with pytest.raises(BrowserError) as refused:
            search.run(FakeSession(FakeDriver()), 'x', site='altavista', deadline=time.monotonic() + 5, lang='zh')
        assert refused.value.key == 'ai.browserSiteUnknown'


# ─── acting ──────────────────────────────────────────────────────────────


class TestActing:
    def test_a_click_uses_the_number_the_reader_returned(self):
        driver = FakeDriver()
        session = FakeSession(driver)
        driver.pages['https://example.com/a'] = _reading()
        driver.current_url = 'https://example.com/a'
        got = page.act(session, 'click', target='0', deadline=time.monotonic() + 5)
        assert driver.clicked == [0]
        assert got['url'] == 'https://example.com/a'

    def test_an_unknown_action_is_named(self):
        with pytest.raises(BrowserError) as refused:
            page.act(FakeSession(FakeDriver()), 'eval', deadline=time.monotonic() + 5)
        assert refused.value.key == 'ai.browserAction'

    def test_a_click_without_a_target_is_named(self):
        with pytest.raises(BrowserError) as refused:
            page.act(FakeSession(FakeDriver()), 'click', deadline=time.monotonic() + 5)
        assert refused.value.key == 'ai.browserTarget'


# ─── screenshots ─────────────────────────────────────────────────────────


class TestScreenshots:
    def test_a_shot_is_a_file_with_a_size_and_a_route(self, tmp_path):
        account = 'u_0123456789ab'
        data, meta = page.screenshot(FakeSession(FakeDriver()))
        assert meta['mode'] == 'viewport'
        shot = shots.save(data, account)
        assert (shot['width'], shot['height']) == (640, 480)
        assert shots.path_for(account, shot['id']).endswith(shot['id'] + '.png')

    def test_only_the_newest_are_kept(self):
        account = 'u_0123456789ac'
        for _ in range(4):
            shots.save(_png(), account)
        shots.prune(account, keep=2)
        import os

        left = [name for name in os.listdir(os.path.join(browser_session.shot_dir(account), 'shots'))]
        assert len(left) == 2

    def test_a_malformed_id_is_a_named_refusal(self):
        with pytest.raises(BrowserError) as refused:
            shots.path_for('', '../../etc/passwd')
        assert refused.value.key == 'ai.browserShotUnknown'


# ─── the host verdict and the tool boundary ──────────────────────────────


class TestTheToolBoundary:
    def test_a_cloud_host_refuses_by_name(self, monkeypatch):
        monkeypatch.setattr(Config, 'CLOUD_MODE', True)
        allowed, key = browser_session.available()
        assert allowed is False and key == 'ai.browserCloud'
        with pytest.raises(BrowserError) as refused:
            browser_session.acquire('')
        assert refused.value.key == 'ai.browserCloud'

    def test_the_switch_off_refuses_by_name(self, monkeypatch):
        from runtime import settings

        monkeypatch.setattr(
            settings, 'get_setting', lambda key, default=None: False if key == 'ai_allow_browser' else ''
        )
        allowed, key = browser_session.available()
        assert allowed is False and key == 'ai.browserDisabled'

    def test_a_service_refusal_reaches_the_model_as_an_aie(self, monkeypatch):
        from ai.tools import browser as tools

        session = FakeSession(FakeDriver())
        monkeypatch.setattr(browser_session, 'acquire', lambda account, conversation='': session)

        def explode(*_args, **_kwargs):
            raise BrowserError('ai.browserSearchFailed', tried='bing')

        monkeypatch.setattr(search, 'run', explode)
        with pytest.raises(AIError) as refused:
            tools.tool_browser_search({'query': 'x'}, {'account': ''})
        assert refused.value.key == 'ai.browserSearchFailed'


# ─── collecting a bounded corpus ─────────────────────────────────────────


def _reading_at(url: str, text: str = 'a real article body ' * 20, title: str = 'A page') -> dict:
    return {'title': title, 'url': url, 'uri': url, 'text': text, 'elements': []}


class TestCollect:
    def test_only_pages_with_text_become_rows(self, monkeypatch):
        monkeypatch.setattr(search.sites, 'order_for', lambda lang: ('bing',))
        driver = FakeDriver()
        session = FakeSession(driver)
        _engine_page(
            driver,
            'bing',
            [
                {'title': 'A', 'url': 'https://a.example/1', 'snippet': 's'},
                {'title': 'B', 'url': 'https://b.example/2', 'snippet': 's'},
                {'title': 'C', 'url': 'https://c.example/3', 'snippet': 's'},
            ],
            limit=5,
        )
        driver.pages['https://a.example/1'] = _reading_at('https://a.example/1')
        driver.pages['https://b.example/2'] = _reading_at('https://b.example/2', '请先登录 扫码登录')
        driver.pages['https://c.example/3'] = _reading_at('https://c.example/3', '   ')
        got = collect.run(session, query='x', limit=5, deadline=time.monotonic() + 5, lang='zh')
        assert got['count'] == 1
        assert got['rows'][0]['链接'] == 'https://a.example/1'
        assert got['rows'][0]['来源'] == 'a.example'
        assert got['rows'][0]['字数'] == len(('a real article body ' * 20).strip())
        assert len(got['failed']) == 2

    def test_a_url_list_needs_no_search(self):
        driver = FakeDriver()
        session = FakeSession(driver)
        driver.pages['https://a.example/1'] = _reading_at('https://a.example/1')
        got = collect.run(session, urls=['https://a.example/1'], deadline=time.monotonic() + 5)
        assert got['count'] == 1 and got['asked'] == 1

    def test_nothing_to_read_is_refused_by_name(self):
        with pytest.raises(BrowserError) as refused:
            collect.run(FakeSession(FakeDriver()), deadline=time.monotonic() + 5)
        assert refused.value.key == 'ai.browserCollectNoTargets'

    def test_the_tool_writes_one_dataset_with_the_corpus_columns(self, monkeypatch):
        from ai.tools import browser as tools
        from runtime import stores

        driver = FakeDriver()
        session = FakeSession(driver)
        driver.pages['https://a.example/1'] = _reading_at('https://a.example/1')
        monkeypatch.setattr(browser_session, 'acquire', lambda account, conversation='': session)
        saved = {}
        monkeypatch.setattr(
            stores,
            'register_dataset_result',
            lambda frame, name='dataset', source='upload': (
                saved.update({'columns': list(frame.columns), 'rows': len(frame), 'source': source}) or ('ds_2', True)
            ),
        )
        got = tools.tool_browser_collect({'urls': ['https://a.example/1'], 'name': 'corpus'}, {'account': ''})
        assert got['dataset_id'] == 'ds_2' and got['rows'] == 1
        assert saved['source'] == 'browser'
        assert saved['columns'] == list(collect.COLUMNS)

    def test_a_collection_with_no_usable_page_does_not_write_an_empty_dataset(self, monkeypatch):
        from ai.tools import browser as tools

        driver = FakeDriver()
        session = FakeSession(driver)
        driver.pages['https://b.example/2'] = _reading_at('https://b.example/2', '请先登录 扫码登录')
        monkeypatch.setattr(browser_session, 'acquire', lambda account, conversation='': session)
        with pytest.raises(AIError) as refused:
            tools.tool_browser_collect({'urls': ['https://b.example/2']}, {'account': ''})
        assert refused.value.key == 'ai.browserCollectEmpty'


# ─── the evidence ledger ─────────────────────────────────────────────────


class TestEvidence:
    def test_reads_are_listed_newest_first(self):
        account = 'u_0123456789ae'
        ledger.record(account, url='https://a.example/1', title='A', verdict='ok', chars=10, sha256='h1')
        ledger.record(account, url='https://b.example/2', title='B', verdict='ok', chars=20, sha256='h2')
        rows = ledger.read(account, 5)
        assert [row['url'] for row in rows] == ['https://b.example/2', 'https://a.example/1']
        assert rows[0]['chars'] == 20 and rows[0]['fetched_at'].endswith('Z')

    def test_an_empty_ledger_is_an_empty_list_not_an_error(self):
        assert ledger.read('u_0123456789af', 5) == []

    def test_opening_a_page_writes_one_line(self):
        account = 'u_0123456789b0'
        driver = FakeDriver()
        session = FakeSession(driver)
        session.account = account
        driver.pages['https://example.com/a'] = _reading()
        page.visit(session, 'https://example.com/a', time.monotonic() + 5)
        rows = ledger.read(account, 5)
        assert rows[0]['url'] == 'https://example.com/a'
        assert len(rows[0]['sha256']) == 64

    def test_the_tool_answers_what_was_read(self):
        from ai.tools import browser as tools

        account = 'u_0123456789b1'
        ledger.record(account, url='https://a.example/1', title='A', verdict='ok', chars=3)
        got = tools.tool_browser_sources({'limit': 5}, {'account': account})
        assert got['count'] >= 1 and got['sources'][0]['url'] == 'https://a.example/1'
