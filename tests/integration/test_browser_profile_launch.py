"""Real Chrome: the profile setting has to reach the browser, and the directory has to persist.

Everything else about this feature is policy in Python (which directory, whether to
plant the saved cookie file). The one thing only a browser can answer is whether
``--user-data-dir`` is actually applied — a mistyped argument is silently ignored by
Chrome, which would leave every run looking successful while each one still started
as a brand-new device.

The effect is measured the way a localized browser allows: ``chrome://version`` prints
its labels in the UI language (个人资料路径 beside "Profile Path"), so rather than parse
that page this asks whether **Chrome wrote its own files into the directory we named** —
anything beside our marker. A browser that ignored the flag leaves that directory ours
alone. Local pages only: this tier performs no server writes and reaches no site.
"""

import contextlib
import json
import os
import threading
import time

import pytest
from device_policy import REQUIRE_BROWSER_ENV, unavailable
from sessions import profiles

from crawlers import get_crawler

pytestmark = [pytest.mark.integration, pytest.mark.enable_socket]


def _chrome_files(path: str) -> set:
    """What Chrome itself put into this user-data-dir (our marker excluded)."""
    if not os.path.isdir(path):
        return set()
    return set(os.listdir(path)) - {profiles.MARKER}


def _launch(cookie_dir=None):
    """A crawler browser, or a skip: this tier is not applicable without Chrome."""
    try:
        return get_crawler('bilibili', headless=True, cookie_dir=cookie_dir)
    except Exception as e:
        unavailable(f'Chrome/chromedriver unavailable: {e}', REQUIRE_BROWSER_ENV)


def _booted(driver):
    """One navigation, so the browser has had a reason to open its profile."""
    with contextlib.suppress(Exception):
        driver.get('about:blank')


@pytest.fixture
def rooted(tmp_path, monkeypatch):
    root = str(tmp_path / 'profiles')

    def _setting(key):
        return {'use_browser_profile': True, 'browser_profile_dir': root, 'profile_lock_timeout': 20}[key]

    monkeypatch.setattr(profiles, 'get_setting', _setting)
    return root


def test_chrome_populates_the_directory_it_was_given(rooted, tmp_path):
    crawler = _launch()
    try:
        _booted(crawler.driver)
        target = str(tmp_path / 'profiles' / 'bilibili')
        assert _chrome_files(target), f'--user-data-dir never reached the browser; {target} holds only our own files'
    finally:
        crawler.close()


def test_two_workflows_on_one_profile_both_come_up_and_never_together(rooted, tmp_path):
    """The failure this exists to prevent, reproduced the way the user met it.

    A parallel canvas starts its workflows at the same instant, so two chromedrivers
    pre-write the same profile's preferences file together and one of them dies with
    ``session not created: failed to write prefs file`` — measured at 2 failures in 8
    barrier-synchronised attempts, which is why a single attempt would be a weak test
    and three of them are run here.

    What has to be true afterwards: every browser came up, each inside the directory
    it was assigned, and no two of them were alive at the same moment.
    """
    target = str(tmp_path / 'profiles' / 'bilibili')
    lifetimes = []
    record = threading.Lock()

    def attempt(round_no):
        barrier = threading.Barrier(2)
        errors = []

        def worker():
            try:
                barrier.wait(timeout=30)
                crawler = get_crawler('bilibili', headless=True, cookie_dir=None)
            except Exception as e:  # the clash we are hunting, if it still happens
                errors.append(f'{type(e).__name__}: {str(e).splitlines()[0][:160]}')
                return
            started = time.monotonic()
            try:
                _booted(crawler.driver)
            finally:
                with record:
                    lifetimes.append((round_no, started, time.monotonic()))
                crawler.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(90)
        return errors

    for round_no in range(3):
        failures = attempt(round_no)
        assert not failures, f'round {round_no}: two sessions in one profile still clash: {failures}'

    assert len(lifetimes) == 6, lifetimes
    clashing = [
        (a, b) for index, a in enumerate(lifetimes) for b in lifetimes[index + 1 :] if a[1] < b[2] and b[1] < a[2]
    ]
    assert not clashing, f'one profile held two browsers at once: {clashing}'
    assert _chrome_files(target), 'the browsers never touched the profile they were given'


def test_a_second_crawler_reuses_the_directory_and_stops_planting(rooted, tmp_path, monkeypatch):
    """The marker is what makes the second run keep its own session.

    ``session_cookies.plant`` is spied rather than the crawl inspected, because the outcome that
    matters is "the saved snapshot was not pushed over a live profile" — a run that came back
    with rows would not show that at all. The two navigations the seed would make are stubbed:
    this case is about the import policy, and the tier reaches no site.
    """
    from crawlers.core import session_cookies
    from crawlers.core.crawler import Crawler

    def settled(self, url):
        self.navigation_settled = True
        return True

    monkeypatch.setattr(Crawler, '_navigate', settled)
    monkeypatch.setattr(Crawler, '_parked_on_internal_page', lambda self: False)

    planted = []

    def spy(driver, cookies):
        planted.append(len(cookies))
        # Accepted, nothing left over: a spy that reported refusals would send
        # ``_load_cookies`` walking on to the next host, and the count below would
        # measure the host list instead of the import policy.
        return len(cookies), []

    monkeypatch.setattr(session_cookies, 'plant', spy)
    cookies = tmp_path / 'cookies'
    cookies.mkdir(parents=True, exist_ok=True)
    entry = '[{"name": "TESTONLY", "value": "x", "domain": ".bilibili.com"}]'
    (cookies / 'bilibili_cookies.json').write_text(entry, encoding='utf-8')
    target = str(tmp_path / 'profiles' / 'bilibili')

    first = _launch(cookie_dir=str(cookies))
    try:
        _booted(first.driver)
    finally:
        first.close()
    second = _launch(cookie_dir=str(cookies))
    try:
        _booted(second.driver)
    finally:
        second.close()

    assert planted == [1], f'expected one import and then silence, saw {planted}'
    assert first.cookie_path and os.path.isfile(first.cookie_path), 'the first launch was handed no saved file'
    assert second.cookie_path is None, 'the second launch was handed the saved file again'
    assert profiles.is_used('bilibili') and profiles.is_imported('bilibili')
    assert _chrome_files(target), 'the second run did not boot in the first run’s profile either'


def test_turning_profiles_off_leaves_the_persistent_directory_untouched(rooted, tmp_path, monkeypatch):
    unused = tmp_path / 'unused'

    def _setting(key):
        return {'use_browser_profile': False, 'browser_profile_dir': str(unused), 'profile_lock_timeout': 20}[key]

    monkeypatch.setattr(profiles, 'get_setting', _setting)
    crawler = _launch()
    try:
        _booted(crawler.driver)
    finally:
        crawler.close()
    assert not unused.exists(), f'a disabled profile still created {unused}'


# A 1x1 PNG, so the only thing that can stop it from having a size is the browser
# refusing to fetch/decode images at all.
_PIXEL = (
    'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ'
    'AAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
)
_IMAGE_PAGE = 'data:text/html,<img id="i" src="' + _PIXEL + '">'


def _picture_width(driver) -> int:
    driver.get(_IMAGE_PAGE)
    return int(driver.execute_script("return document.getElementById('i').naturalWidth || 0;"))


def _profile_block(dir_path: str):
    """What the profile itself remembers about images, or None if it says nothing."""
    prefs = os.path.join(dir_path, 'Default', 'Preferences')
    if not os.path.isfile(prefs):
        return None
    with open(prefs, encoding='utf-8') as fh:
        data = json.load(fh)
    return (data.get('profile') or {}).get('managed_default_content_settings', {}).get('images')


def test_a_crawl_poisons_the_profile_with_no_images_and_a_login_window_undoes_it(rooted, tmp_path):
    """The bug the user met: 登录窗口 opened a page with no QR code to scan.

    The blocker a crawl passes as a session preference is written into the
    *persistent* profile and outlives the session, so 'login windows just omit it'
    — the first fix, and the assertion that shipped with it — inherits the block
    instead of lifting it. Only Chrome can demonstrate that half, which is why this
    measures the file on disk and then asks a real page whether its picture loaded.
    """
    target = str(tmp_path / 'profiles' / 'bilibili')

    crawl = _launch()
    try:
        assert _picture_width(crawl.driver) == 0, 'a crawl should not be paying for pictures'
    finally:
        crawl.close()
    assert _profile_block(target) == 2, (
        'the premise of the fix is gone: the profile no longer remembers the crawl’s blocker, '
        'so check whether Chrome changed before changing the code back'
    )

    login = get_crawler('bilibili', headless=True, for_login=True)
    try:
        assert _picture_width(login.driver) > 0, 'a login window on a profile that crawled has no QR code to scan'
    finally:
        login.close()
    assert _profile_block(target) == 1, 'the human-facing answer should be left in the profile it overwrote'
