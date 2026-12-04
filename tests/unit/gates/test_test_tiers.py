"""The test tiers themselves are under test.

Which tier runs by default is not a documentation question: ``pytest.ini``'s
``addopts`` is the only thing standing between ``pytest -q`` and an hour of real
crawling, and ``live_quick`` is the tier the project now runs before every change.
Both facts are config plus a hand-picked marker on nine tests, so a marker deleted
in a refactor or a platform that quietly grows a live file would leave the daily
tier believing it covers a platform it never visits.

Read statically on purpose — importing the live modules would start a browser.
"""

import ast
import configparser
import contextlib
import json
import sys
from pathlib import Path

import pytest
from capabilities.registry import CAPABILITIES
from runtime.state import cookie_manager, history_service

pytestmark = pytest.mark.unit

REPO_ROOT = Path(__file__).resolve().parents[3]
PYTEST_INI = REPO_ROOT / 'pytest.ini'
LIVE_DIR = REPO_ROOT / 'tests' / 'live_site'
INTEGRATION_DIR = REPO_ROOT / 'tests' / 'integration'
TESTS_DIR = REPO_ROOT / 'tests'

#: The device tier's loud-failure switches, and the reason they exist. Read from the
#: conftest rather than imported: importing a conftest by name is not a supported pytest
#: shape, and this is a rule about the FILE (a probe must be wired, not merely named).
REQUIRE_BROWSER_ENV = 'CRAWLER_REQUIRE_BROWSER'
REQUIRE_OLLAMA_ENV = 'CRAWLER_REQUIRE_OLLAMA'
REQUIRE_CATBUS_ENV = 'CIXI_REQUIRE_CATBUS'

#: ``live_quick`` exists to be short. Nine today; the ceiling is where a future
#: "just add one more" has to say why out loud instead of silently doubling the
#: time every change costs.
QUICK_BUDGET = 12


def _marker_names(decorator: ast.expr) -> set:
    """Marker names a decorator expression applies, ``pytest.mark.x`` and bare ``x`` alike."""
    names = set()
    for node in ast.walk(decorator):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute):
            if isinstance(node.value.value, ast.Name) and node.value.value.id == 'pytest' and node.value.attr == 'mark':
                names.add(node.attr)
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == 'mark':
            names.add(node.attr)
    return names


def _quick_marks_inside(node: ast.AST) -> bool:
    """True when a ``pytest.param(..., marks=pytest.mark.live_quick)`` appears below."""
    for child in ast.walk(node):
        if isinstance(child, ast.Call) and getattr(child.func, 'id', '') == 'param':
            if any(_marker_names(kw.value) & {'live_quick'} for kw in child.keywords if kw.arg == 'marks'):
                return True
            for arg in child.args:
                if _marker_names(arg) & {'live_quick'}:
                    return True
    return False


def _live_files() -> list:
    """(path, module markers, {test name: (is quick, platforms it crawls, regions)}) per live file."""
    out = []
    for path in sorted(LIVE_DIR.glob('test_*.py')):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        module_marks = set()
        literals = {}
        called = {}
        quick = {}
        regions = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and any(
                getattr(target, 'id', '') == 'pytestmark' for target in node.targets
            ):
                for child in ast.walk(node.value):
                    if isinstance(child, ast.Attribute) and child.attr != 'mark':
                        module_marks.add(child.attr)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                own, refs = set(), set()
                for child in ast.walk(node):
                    if isinstance(child, ast.Constant) and isinstance(child.value, str):
                        own.add(child.value)
                    elif isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):
                        refs.add(child.id)
                    elif isinstance(child, ast.Attribute):
                        refs.add(child.attr)
                literals[node.name] = own
                called[node.name] = refs
                if node.name.startswith('test_'):
                    marks = set(module_marks)
                    for dec in node.decorator_list:
                        marks |= _marker_names(dec)
                    quick[node.name] = bool(marks & {'live_quick'}) or _quick_marks_inside(
                        ast.Module(body=[node], type_ignores=[])
                    )
                    regions[node.name] = marks & {'live_cn', 'live_os'}
        platforms = {name: _platforms_of(name, literals, called) for name in quick}
        out.append(
            (
                path,
                module_marks,
                {name: (is_quick, platforms[name], regions[name]) for name, is_quick in quick.items()},
            )
        )
    return out


def _platforms_of(name: str, literals: dict, called: dict) -> set:
    """The crawl-matrix platforms one test really visits — its own string literals
    plus those of the helpers it calls, transitively inside the same file.

    The whole file is the wrong unit: a comment module that also holds a zhihu
    case would otherwise mark itself as covering zhihu even when only its weibo
    case is in the quick tier, and the gap that leaves is exactly what this checks.
    """
    known = {capability.platform for capability in CAPABILITIES}
    seen, out, queue = {name}, set(), [name]
    while queue:
        current = queue.pop()
        out |= literals.get(current, set()) & known
        for ref in called.get(current, set()):
            if ref in literals and ref not in seen:
                seen.add(ref)
                queue.append(ref)
    return out


class TestDefaultFilter:
    def test_the_fast_tier_excludes_every_real_network_tier(self):
        """One missing name in this filter turns ``pytest -q`` into a crawl run."""
        parser = configparser.ConfigParser()
        parser.read_string(PYTEST_INI.read_text(encoding='utf-8'))
        addopts = parser['pytest']['addopts']
        expression = addopts.split('-m')[1]
        for marker in ('integration', 'live_ollama', 'live_site', 'live_quick'):
            assert f'not {marker}' in expression, f'{marker} would run on a plain pytest: {addopts}'

    def test_every_excluded_tier_has_a_versioned_way_to_run_it(self):
        """The filter proves a tier will not run by accident; this proves it CAN run on purpose.

        The old guard was one-directional: deleting the last ``live_quick`` case (or the
        documented command) left a green suite with no path to the tier the docs promised.
        """
        docs = (REPO_ROOT / 'docs' / 'development.md').read_text(encoding='utf-8')
        command_lines = [line for line in docs.splitlines() if 'pytest' in line and ' -m ' in line]
        for marker in ('integration', 'live_ollama', 'live_quick', 'live_site'):
            assert any(marker in line for line in command_lines), (
                f'{marker} is excluded by addopts but no versioned command runs it: {command_lines}'
            )

    def test_the_quick_marker_is_registered(self):
        declared = PYTEST_INI.read_text(encoding='utf-8')
        assert 'live_quick:' in declared, 'an unregistered marker is a warning away from being a typo'


class TestQuickTier:
    def test_quick_cases_exist_and_the_tier_stays_short(self):
        quick = [
            f'{path.name}::{name}'
            for path, _marks, tests in _live_files()
            for name, (is_quick, _platforms, _regions) in tests.items()
            if is_quick
        ]
        assert quick, 'nothing is marked live_quick, so the daily tier runs nothing'
        assert len(quick) <= QUICK_BUDGET, f'{len(quick)} quick cases, budget {QUICK_BUDGET}: {quick}'

    def test_every_crawlable_platform_is_visited_by_the_quick_tier(self):
        """The point of the split: a change must still meet every platform once.

        A new live file that designates no representative would leave its platform
        in the full tier only, and the full tier now runs at acceptance, not per
        change — a silent gap exactly as wide as the one this marker replaced.
        """
        covered = set()
        for _path, _marks, tests in _live_files():
            for is_quick, platforms, _regions in tests.values():
                if is_quick:
                    covered |= platforms
        missing = {capability.platform for capability in CAPABILITIES} - covered
        assert not missing, f'no live_quick case reaches these platforms: {sorted(missing)}'

    def test_quick_never_escapes_the_live_directory(self):
        """``live_quick`` is a subset of the live tier by construction: every case
        with it must also carry ``live_site``, or ``-m live_site`` stops being the
        full pass and the acceptance run quietly shrinks."""
        offenders = [
            f'{path.name}::{name}'
            for path, module_marks, tests in _live_files()
            for name, (is_quick, _platforms, _regions) in tests.items()
            if is_quick and 'live_site' not in module_marks
        ]
        assert not offenders, f'marked quick but not live: {offenders}'

    def test_no_module_marks_itself_quick_wholesale(self):
        """A module-level marker makes *every* case in it part of the daily tier,
        which is how a short tier silently becomes the long one again."""
        wholesale = [path.name for path, module_marks, _tests in _live_files() if 'live_quick' in module_marks]
        assert not wholesale, f'module-level live_quick in {wholesale}; mark one representative instead'


class TestRegionSplit:
    """``live_cn`` and ``live_os`` exist because one machine cannot be in two networks at
    once: with a VPN up douyin answers 502, without one x.com never loads. A case in the
    wrong group is not slow, it is **unrunnable** — and it fails as "0 rows", which reads
    as a broken crawler and sends somebody to read crawl code that was fine.

    The region is never restated here: it comes from the crawl matrix, so a platform whose
    network requirement changes moves its tests instead of leaving a copy behind.
    """

    def test_both_region_markers_are_registered(self):
        declared = PYTEST_INI.read_text(encoding='utf-8')
        for marker in ('live_cn', 'live_os'):
            assert f'{marker}:' in declared, f'{marker} runs under every filter and a typo stays silent'

    def test_every_live_case_declares_exactly_one_network(self):
        missing = [
            f'{path.name}::{name}'
            for path, _marks, tests in _live_files()
            for name, (_quick, _platforms, regions) in tests.items()
            if len(regions) != 1
        ]
        assert not missing, f'live cases without exactly one network marker: {missing}'

    def test_a_case_never_claims_the_wrong_network(self):
        """The matrix owns each platform's network, so the marker has to agree with it.

        A case that names no crawlable platform at all (it reaches the site through a
        helper whose literals live elsewhere) is left to the test above rather than
        guessed at here.
        """
        from capabilities.registry import region_of

        #: The marker is a pytest name, the region is a matrix value; one mapping here is
        #: the only place the two spellings meet.
        marker_of = {'cn': 'live_cn', 'overseas': 'live_os'}
        wrong = []
        for path, _marks, tests in _live_files():
            for name, (_quick, platforms, regions) in tests.items():
                wanted = {marker_of[region] for region in (region_of(p) for p in platforms) if region}
                if wanted and not wanted <= regions:
                    wrong.append(f'{path.name}::{name}: matrix says {sorted(wanted)}, marked {sorted(regions)}')
        assert not wrong, 'the network marker disagrees with the crawl matrix:\n  ' + '\n  '.join(wrong)

    def test_each_network_has_a_quick_representative(self):
        """The point of the split is two short runs the user can choose to do, one per
        network. A group with no quick case means switching networks for nothing — and
        the daily gate quietly covering only half the platforms."""
        for marker in ('live_cn', 'live_os'):
            quick = [
                f'{path.name}::{name}'
                for path, _marks, tests in _live_files()
                for name, (is_quick, _platforms, regions) in tests.items()
                if is_quick and marker in regions
            ]
            assert quick, f'no live_quick case in {marker}: that network is only visited by the hour-long pass'

    def test_the_matrix_names_no_network_but_the_two(self):
        """A typo in a ``region=`` reads as "no opinion" everywhere, and the pre-run
        dialog would stay silent about an overseas platform forever."""
        from capabilities.registry import REGIONS

        assert REGIONS == ('cn', 'overseas')
        assert {capability.region for capability in CAPABILITIES} <= set(REGIONS)

    def test_the_warning_switch_hides_the_question_and_nothing_else(self):
        """Turning the dialog off must not change what a run does — the split of the
        live tier and the crawl itself read the matrix, never this setting."""
        from runtime.settings_schema import DEFAULTS

        assert DEFAULTS['ask_overseas_network'] is True, 'asking is the default until somebody says otherwise'
        gate = (REPO_ROOT / 'backend' / 'runtime' / 'gate.py').read_text(encoding='utf-8')
        assert 'ask_overseas_network' not in gate, 'a cosmetic dialog must not be wired into what actually runs'


class TestIsolationRunsBeforeTheAppIsImported:
    """No test module may import ``app`` at module level, because collection beats every fixture.

    ``app.py`` freezes paths into module-level singletons at its own import
    (``cookie_manager = CookieManager(Config.COOKIE_DIR)``, ``history_service`` opening
    ``data/history.db``). pytest imports every collected file during collection — before any fixture
    runs, and regardless of marker filters, since a deselected file is still imported. So the
    harness redirects at conftest **import** time instead, which reaches the whole suite no matter
    what a test file imports and when.

    This rule is the second lock on the same door, and it stays locked for two reasons: a redirect
    that has to beat collection is one refactor away from being a fixture again, and an early
    ``import app`` drags Flask, pandas and sklearn into every collection, including the ``-q`` run
    of a single unit test.

    Measured consequence, recorded in ``docs/crawler_notes.md``: one integration file with
    ``from app import _close_login_browser`` at the top made ``/api/cookies/save`` write
    ``{'name': 'SUB', 'value': 'x'}`` into the user's own ``data/cookies/weibo_cookies.json``, and a
    delete case removed the entries that were really there — while the suite reported green.
    """

    def _module_level_app_imports(self, path: Path) -> list:
        tree = ast.parse(path.read_text(encoding='utf-8'), filename=str(path))
        found = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                found += [(node.lineno, alias.name) for alias in node.names if alias.name.split('.')[0] == 'app']
            elif isinstance(node, ast.ImportFrom) and (node.module or '').split('.')[0] == 'app':
                found.append((node.lineno, f'from {node.module} import ...'))
        return found

    def test_no_test_file_imports_the_app_module_at_top_level(self):
        offenders = []
        for path in sorted((REPO_ROOT / 'tests').rglob('*.py')):
            if '__pycache__' in str(path):
                continue
            offenders += [(path, hit) for hit in self._module_level_app_imports(path)]
        assert not offenders, [
            f'{path.relative_to(REPO_ROOT)}:{line} imports the application at module level, which '
            'collection does before any fixture — take the app_module fixture (or import inside the '
            'test) so the app is imported by something that runs after the harness is in place'
            for path, (line, _) in offenders
        ]

    def test_the_app_singleton_itself_writes_inside_the_throwaway_root(self, data_root, app_module):
        """The other half: the captured string, not the Config attribute it came from.

        Asserted against the live singleton rather than against ``Config``, because it is
        ``cookie_manager.cookie_dir`` that a cookie save actually writes through — and that is the
        value a too-early import would have frozen onto the user's directory.
        """
        captured = Path(cookie_manager.cookie_dir).resolve()
        assert captured.is_relative_to(data_root.resolve()), (
            f'the application under test writes cookies to {captured}, outside the throwaway root '
            f'{data_root} — something captured the real path before the harness redirected it'
        )


class _FakeConfig:
    """Stands in for ``session.config`` with the one attribute the hook reaches for.

    Deliberately has **no** ``workerinput`` — that is how the hook tells a controller from an
    xdist worker, and a fake that defined it would take the raise-instead-of-report branch.
    """

    class _Plugins:
        def getplugin(self, _name):
            return None

    pluginmanager = _Plugins()


class _FakeSession:
    def __init__(self):
        self.exitstatus = pytest.ExitCode.OK
        self.config = _FakeConfig()


class TestUserDirectoryStaysReadOnly:
    """The suite reads the user's ``data/`` (cookies, profiles) and must never write to it.

    This is the guard that does not depend on anybody remembering an import rule. It exists because
    the same accident happened twice: paths captured at import time land on the real directory when
    the redirect arrives too late, and once the app's singletons hold a real path, no fixture can
    move them again — a cookies test then overwrote and deleted saved cookies while the suite said
    green. Two halves, both under test here: :func:`_isolate_paths` runs at conftest import (before
    collection), and :func:`pytest_sessionfinish` compares the two directories at the end.
    """

    def _every_captured_path(self) -> dict:
        """Each place a module-level singleton wrote down a path, as it stands right now."""
        from core.config import Config
        from runtime import settings

        from analyzers import ml_base

        found = {
            'Config.DATA_DIR': Config.DATA_DIR,
            'Config.COOKIE_DIR': Config.COOKIE_DIR,
            'Config.EXPORT_DIR': Config.EXPORT_DIR,
            'Config.WORKFLOW_DIR': Config.WORKFLOW_DIR,
            'Config.LLM_CHECKPOINT_DIR': Config.LLM_CHECKPOINT_DIR,
            'Config.BROWSER_PROFILE_DIR': Config.BROWSER_PROFILE_DIR,
            'Config.LOG_DIR': Config.LOG_DIR,
            'Config.RUNS_DB': Config.RUNS_DB,
            'Config.DATASETS_DB': Config.DATASETS_DB,
            'runtime.settings._PATH': settings._PATH,
            'ml_base.MODEL_DIR': ml_base.MODEL_DIR,
            # Both singletons are built while ``state`` is imported, which conftest does during
            # collection — so this asks the question unconditionally now that neither of them is
            # an ``app`` attribute. They are the same never-rebound objects the app reads.
            'runtime.state.cookie_manager.cookie_dir': cookie_manager.cookie_dir,
            'runtime.state.history_service.db_path': history_service.db_path,
        }
        return found

    def test_every_path_captured_at_import_points_at_the_throwaway_root(self, data_root):
        outside = {
            name: str(value)
            for name, value in self._every_captured_path().items()
            if not Path(str(value)).resolve().is_relative_to(data_root.resolve())
        }
        assert not outside, (
            f'these captured a path outside the isolated root {data_root}: {outside} — a test that '
            'writes through any of them is writing into the user directory'
        )

    def test_the_diff_reports_what_appeared_vanished_or_moved(self):
        import isolation_guard

        before = {
            'data/a.json': ('file', 10, 111),
            'data/gone.json': ('file', 5, 222),
            'data/same.json': ('file', 7, 333),
            'data/chrome_profile/weibo': ('profile', 0, 0),
        }
        now = {
            'data/a.json': ('file', 10, 111),
            'data/new.json': ('file', 4, 444),
            'data/same.json': ('file', 7, 999),  # rewritten to the same size
            'data/chrome_profile/weibo': ('profile', 0, 0),
        }
        added, removed, changed = isolation_guard.diff(before, now)
        assert added == ['data/new.json'], added
        assert removed == ['data/gone.json'], removed
        assert changed == ['data/same.json'], changed
        assert isolation_guard.diff(before, before) == ([], [], []), 'a clean run must say nothing'

    def test_the_check_itself_is_quiet_on_a_read_only_session(self):
        """Fingerprinting ``data/`` twice, with nothing but reads in between, must say nothing.

        The live tier opens the user's real cookie files and profile markers; if merely reading
        them moved an entry, the guard would cry wolf every run and be silenced within a week.
        """
        import isolation_guard

        first = isolation_guard.fingerprint()
        for key, tag in list(first.items())[:20]:
            path = REPO_ROOT / key
            if tag[0] == 'file' and path.is_file():
                # A Chrome profile file can be locked by a browser the user has open; skipping it
                # costs this check nothing, since it is the *fingerprint* that must not move.
                with contextlib.suppress(OSError), path.open('rb') as handle:
                    # Bounded: the fingerprint only needs a read to happen, and ``data/updates``
                    # can hold a 4 GiB package. ``read_bytes`` turned this check into an OOM.
                    handle.read(64 * 1024)
        assert isolation_guard.diff(first, isolation_guard.fingerprint()) == ([], [], [])

    def _fake_user_directory(self, monkeypatch, tmp_path):
        """A miniature ``data/`` + ``logs/`` with the guard pointed at it.

        The real one cannot be used to test a *write* exemption: this suite is not allowed to
        write into it, which is the very rule under test.
        """
        import isolation_guard

        (tmp_path / 'data' / 'cookies').mkdir(parents=True)
        (tmp_path / 'data' / 'chrome_profile').mkdir(parents=True)
        (tmp_path / 'logs').mkdir(parents=True)
        (tmp_path / 'data' / 'cookies' / 'weibo_cookies.json').write_text('[]', encoding='utf-8')
        (tmp_path / 'data' / 'chrome_profile' / 'weibo').mkdir()
        (tmp_path / 'logs' / 'app.log').write_text('x', encoding='utf-8')
        monkeypatch.setattr(isolation_guard, 'REPO_ROOT', tmp_path)
        monkeypatch.setattr(isolation_guard, 'PROTECTED_DIRS', (tmp_path / 'data', tmp_path / 'logs'))
        return isolation_guard

    def test_the_profile_flag_needs_an_explicit_yes(self, monkeypatch):
        import isolation_guard

        for value, expected in (('1', True), ('true', True), ('on', True), ('', False), ('0', False), ('no', False)):
            monkeypatch.setenv(isolation_guard.USER_PROFILE_ENV, value)
            assert isolation_guard.uses_user_profile() is expected, f'{value!r} answered wrong'

    def test_the_flag_exempts_the_profile_directory_and_nothing_else(self, monkeypatch, tmp_path):
        """How a browser moving into its own profile reads, and what still counts as a leak.

        A new platform directory under ``data/chrome_profile`` is what a crawl leaves behind; a new
        file under ``data/cookies`` is what a stray test leaves behind. Only the first is excused,
        and only while the operator asked for it — otherwise the flag would be a global mute button
        on the guard that exists because the user's cookies were destroyed once.
        """
        guard = self._fake_user_directory(monkeypatch, tmp_path)
        monkeypatch.setenv(guard.USER_PROFILE_ENV, '1')
        before = guard.fingerprint()
        assert not [key for key in before if key.startswith('data/chrome_profile')], (
            f'the flagged guard still records profile paths: {sorted(before)}'
        )
        # What a crawl leaves: a second platform's directory. And what no test may leave: a cookie.
        (tmp_path / 'data' / 'chrome_profile' / 'douyin').mkdir()
        (tmp_path / 'data' / 'cookies' / 'zhihu_cookies.json').write_text('[]', encoding='utf-8')
        added, _removed, _changed = guard.diff(before, guard.fingerprint())
        assert added == ['data/cookies/zhihu_cookies.json'], added

        monkeypatch.delenv(guard.USER_PROFILE_ENV)
        off_before = guard.fingerprint()
        (tmp_path / 'data' / 'chrome_profile' / 'xiaohongshu').mkdir()
        added, _removed, _changed = guard.diff(off_before, guard.fingerprint())
        assert 'data/chrome_profile/xiaohongshu' in added, (
            f'without the flag a profile directory must still be reported, got {added}'
        )

    def test_a_leak_fails_the_run_and_names_the_path(self, capsys):
        """A leak must change the exit status, because a green line next to it is invisible.

        Verified end to end once by hand — a throwaway test writing ``data/_guard_probe.json`` made
        a run report ``1 passed`` and still exit 1, naming that file. Proved here without writing
        anything into the user directory.
        """
        import isolation_guard

        session = _FakeSession()
        clean = isolation_guard.enforce(session, {'data/_never_written.json': ('file', 1, 1)})
        assert clean is False, 'a missing file was not reported as a leak'
        assert session.exitstatus == pytest.ExitCode.TESTS_FAILED, 'a leak did not fail the run'
        err = capsys.readouterr().err
        assert 'data/_never_written.json' in err, err
        assert isolation_guard.REPORT_HEADLINE in err, err

    def test_a_clean_session_leaves_the_exit_status_alone(self, capsys):
        import isolation_guard

        session = _FakeSession()
        assert isolation_guard.enforce(session, isolation_guard.fingerprint()) is True
        assert session.exitstatus == pytest.ExitCode.OK
        assert isolation_guard.REPORT_HEADLINE not in capsys.readouterr().err

    def test_an_app_imported_before_any_fixture_still_sees_the_throwaway_root(self):
        """The ordering itself, proved in fresh interpreters rather than argued.

        Two children, differing only in whether conftest was imported first: one sees the throwaway
        cookie directory, the other sees the real one. That difference is the whole incident — a
        module-level ``from app import ...`` is exactly "conftest first, then app", and the second
        child is what the harness used to answer. Importing ``config`` writes nothing beyond
        ``makedirs(exist_ok=True)`` on directories that already exist, so the comparison is made
        without opening the application or touching the user's files.
        """
        import subprocess

        def run(source: str) -> dict:
            # check=False on purpose: a child that failed is this assertion's evidence (its stderr
            # is what names the ordering bug), not something to raise past.
            out = subprocess.run(
                [sys.executable, '-c', source], capture_output=True, text=True, timeout=180, check=False
            )
            assert out.returncode == 0, out.stderr[-1500:]
            return json.loads(out.stdout.strip().splitlines()[-1])

        paths = f'sys.path[:0] = [{str(TESTS_DIR)!r}, {str(REPO_ROOT / "backend")!r}]'
        isolated = run(
            '\n'.join(
                (
                    'import json, sys',
                    paths,
                    'import conftest',
                    'from core.config import Config',
                    'print(json.dumps({"cookies": Config.COOKIE_DIR, "root": str(conftest.ISOLATED_ROOT)}))',
                )
            )
        )
        plain = run(
            '\n'.join(
                (
                    'import json, sys',
                    paths,
                    'from core.config import Config',
                    'print(json.dumps({"cookies": Config.COOKIE_DIR}))',
                )
            )
        )
        root = Path(isolated['root']).resolve()
        assert Path(isolated['cookies']).resolve().is_relative_to(root), (
            f'conftest no longer redirects before an early import: {isolated["cookies"]} is outside {root}'
        )
        assert not Path(plain['cookies']).resolve().is_relative_to(root), (
            'a bare config import answered the throwaway root, so the comparison above measured '
            'nothing and this case can no longer catch the incident it exists for'
        )

    def test_the_conftest_hook_is_the_side_that_holds_the_import_time_fingerprint(self):
        """The half that cannot move into a module: pytest has to call it, at both ends of the run.

        Read statically for the same reason the app-import rule is: importing ``conftest`` from a
        test reaches whichever of this tree's four conftest files was collected last, not this one.
        """
        source = (TESTS_DIR / 'conftest.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        names = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        assert 'pytest_sessionfinish' in names, 'the session-finish hook is gone from conftest'
        assert 'PROTECTED_AT_IMPORT = _fingerprint_protected()' in source, (
            'the fingerprint must be taken at conftest import, before collection imports any test '
            'module — a fixture is too late for a path a singleton already captured'
        )
        assert 'enforce(session, PROTECTED_AT_IMPORT)' in source, 'the hook no longer consults the guard'


class TestLiveCrawlerFixture:
    """The helper that holds a platform's turn is under test too — with no browser.

    A case that asks for a second browser of a platform it is *still* holding parks inside
    the gate for ``Config.PLATFORM_GATE_TIMEOUT`` — 900 seconds that look exactly like a
    slow crawl, because the wait happens before the browser exists. That is a property of
    this fixture rather than of any site, so it is checked by driving the fixture itself
    with both ends replaced: :func:`gate.hold` becomes a recorder that refuses an
    overlapping turn, and ``get_crawler`` a stub that closes on command.
    """

    def _drive(self, monkeypatch, raises=None):
        import importlib.util

        from runtime import gate

        import crawlers

        spec = importlib.util.spec_from_file_location('live_conftest_under_test', LIVE_DIR / 'conftest.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        monkeypatch.setattr(module, 'has_cookie', lambda platform: True)

        held: list = []
        events: list = []

        @contextlib.contextmanager
        def fake_hold(platform, log=None, abort=None):
            if platform in held:
                raise AssertionError(f'{platform} held twice by one thread: the next crawler parks in the gate')
            held.append(platform)
            events.append(f'take:{platform}')
            try:
                yield False
            finally:
                held.remove(platform)
                events.append(f'give:{platform}')

        class Stub:
            def __init__(self, platform, use_profile=None, refresh_cookies=False):
                self.platform = platform
                self.use_profile = use_profile
                self.refresh_cookies = refresh_cookies
                self.closed = False

            def close(self):
                self.closed = True

        made: list = []

        def fake_get_crawler(
            platform, headless=True, cookie_dir=None, use_profile=None, refresh_cookies=False, account=''
        ):
            if isinstance(raises, Exception):
                raise raises
            stub = Stub(platform, use_profile, refresh_cookies)
            made.append(stub)
            return stub

        monkeypatch.setattr(gate, 'hold', fake_hold)
        monkeypatch.setattr(crawlers, 'get_crawler', fake_get_crawler)
        # ``__wrapped__`` is the undecorated generator function: pytest refuses to have a
        # fixture called directly, and it is right — but driving the helper's own body is
        # exactly what this class is for, so the decoration is taken off rather than the
        # tier rewritten to need a browser.
        fixture = getattr(module.live_crawler, '__wrapped__', None)
        assert fixture is not None, 'pytest stopped exposing the undecorated fixture'
        generator = fixture('cookies')
        factory = next(generator)

        def finish():
            next(generator, None)

        return factory, events, made, finish

    def test_asking_twice_for_one_platform_hands_the_turn_back_first(self, monkeypatch):
        factory, events, _made, finish = self._drive(monkeypatch)
        try:
            first = factory('zhihu')
            second = factory('zhihu')
            assert events == ['take:zhihu', 'give:zhihu', 'take:zhihu'], events
            assert first.closed, 'the crawler it replaced was left holding a browser'
            assert second is not first and not second.closed
        finally:
            finish()

    def test_two_platforms_may_be_held_at_once(self, monkeypatch):
        # The gate is keyed by platform; a helper that released a *different* platform's
        # turn to make room would take the tier's fidelity back out again.
        factory, events, _made, finish = self._drive(monkeypatch)
        try:
            factory('zhihu')
            factory('weibo')
            assert events == ['take:zhihu', 'take:weibo'], events
        finally:
            finish()

    def test_releasing_by_hand_returns_the_turn_once(self, monkeypatch):
        factory, events, _made, finish = self._drive(monkeypatch)
        try:
            crawler = factory('zhihu')
            factory.release(crawler)
            factory.release(crawler)  # a double release must not give back someone else's turn
            assert events == ['take:zhihu', 'give:zhihu'], events
        finally:
            finish()

    def test_the_teardown_gives_back_what_the_test_never_released(self, monkeypatch):
        factory, events, made, finish = self._drive(monkeypatch)
        factory('zhihu')
        finish()
        assert events == ['take:zhihu', 'give:zhihu'], events
        assert made[0].closed, 'a crawler left open by a test still has to be closed'

    def test_a_profile_held_by_this_tier_stays_red_instead_of_skipping(self, monkeypatch):
        """The one failure mode this fixture must NOT report as "no browser here".

        A profile the previous case has not finished closing raises `ProfileUnavailable`
        after `PROFILE_LOCK_TIMEOUT`, which arrives through the same `Exception` as a
        missing Chrome — and skipping it would turn a serialization bug in this tier into
        a grey line in a run the user is told must be all-green. Seen for real when the
        device + live tiers ran back to back and a 热榜 case skipped for that reason.
        """
        from crawlers.core.faults import ProfileUnavailableError

        factory, _events, _made, finish = self._drive(monkeypatch, raises=ProfileUnavailableError('profile held'))
        with pytest.raises(ProfileUnavailableError):
            factory('weibo')
        finish()

    def test_a_case_may_ask_for_no_profile_and_is_honoured(self, monkeypatch):
        """The boards are measured on a throwaway browser, so their cases have to be able
        to say so; a fixture that dropped the argument would quietly run them on the
        user's real profile instead."""
        factory, _events, made, finish = self._drive(monkeypatch)
        try:
            factory('weibo', use_profile=False)
        finally:
            finish()
        assert made[-1].use_profile is False, 'the request to skip the profile was dropped'

    def test_the_broker_forwards_what_the_panel_says_about_replanting(self, monkeypatch):
        """``refresh_cookies`` is the one door into a profile that is already in use, so the tier
        has to hand the answer over rather than decide for itself — and only for the platform the
        panel actually flagged. Dropping the argument would plant an old snapshot over a live
        session for every platform on every run, which is the harm the import-once rule exists to
        prevent (and, measured 2026-09-26, the thing that got an account risk-flagged).
        """
        from sessions import profiles

        monkeypatch.setattr(profiles, 'needs_refresh', lambda platform, path: platform == 'weibo')
        factory, _events, made, finish = self._drive(monkeypatch)
        try:
            factory('weibo')
            factory('zhihu')
        finally:
            finish()
        assert made[0].refresh_cookies is True, made
        assert made[1].refresh_cookies is False, 'an unused profile imports the saved file by itself'


def _live_conftest():
    """The live tier's own conftest, loaded as a module so its policies are testable at all."""
    import importlib.util

    spec = importlib.util.spec_from_file_location('live_conftest_policy', LIVE_DIR / 'conftest.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _integration_conftest():
    """The device tier's own conftest, loaded as a module so its collection hook is testable.

    Same reason as :func:`_live_conftest`: ``import conftest`` would bind to whichever of this repo's
    four conftest files loaded first, so a policy that lives in one of them can only be reached by path.
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location('integration_conftest_policy', INTEGRATION_DIR / 'conftest.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestLiveTierSessionShape:
    """The live tier has to crawl the way the USER does, and must not spend his account.

    Measured 2026-09-26: the root conftest deletes and recreates its isolated root per process, so
    every live run began in a brand-new Chrome profile with the saved cookie file replanted into it.
    Weibo answers that shape with a login page, and its risk control is filed against the ACCOUNT —
    which is how the tests' throwaway sessions bounced the user's own crawls. Each property below
    is refused with fakes, because a browser is exactly what cannot be spent to prove them.
    """

    def test_the_tier_profile_root_is_its_own_and_outlives_the_run(self):
        module = _live_conftest()
        root = module.LIVE_PROFILE_ROOT
        assert (REPO_ROOT / 'scratchpad') in root.parents, (
            f'the live profile root is not inside the gitignored scratchpad: {root}'
        )
        assert not str(root).startswith(str(REPO_ROOT / 'data' / 'chrome_profile')), (
            f'the live tier would crawl inside the user profiles: {root}'
        )

    def test_the_session_fixture_actually_moves_where_a_crawler_resolves_its_profile(self, monkeypatch, tmp_path):
        """Not "the fixture wrote a setting" but "the product's own resolution now answers the
        tier's directory" — the seam is :func:`sessions.template.root_dir`, which every crawl and
        every marker path goes through."""
        import isolation_guard
        from runtime import settings
        from sessions import profiles

        module = _live_conftest()
        monkeypatch.delenv(isolation_guard.USER_PROFILE_ENV, raising=False)
        target = tmp_path / 'live_profiles'
        monkeypatch.setattr(module, 'LIVE_PROFILE_ROOT', target)
        monkeypatch.setattr(settings, '_PATH', str(tmp_path / 'settings.json'))
        monkeypatch.setattr(settings, '_values', None)
        module.live_profile_root.__wrapped__()
        assert profiles.is_enabled() is True, 'a tier that silently fell back to no profile replants every run'
        assert profiles.root_dir() == str(target.resolve()), profiles.root_dir()

    def test_a_profile_root_inside_the_user_directory_is_refused(self, monkeypatch, tmp_path):
        """The one mistake this fixture could make that would do harm rather than lose fidelity."""
        import isolation_guard
        from runtime import settings

        module = _live_conftest()
        monkeypatch.delenv(isolation_guard.USER_PROFILE_ENV, raising=False)
        monkeypatch.setattr(module, 'LIVE_PROFILE_ROOT', REPO_ROOT / 'data' / 'chrome_profile')
        monkeypatch.setattr(settings, '_PATH', str(tmp_path / 'settings.json'))
        with pytest.raises(AssertionError) as refused:
            module.live_profile_root.__wrapped__()
        assert 'user' in str(refused.value).lower(), refused.value
        assert not (tmp_path / 'settings.json').exists(), 'the refusal must come before anything is written'

    def test_the_operators_flag_hands_the_tier_the_user_own_profiles(self, monkeypatch, tmp_path):
        """The consent is read once, from the guard — so the tier and the guard can never disagree
        about whether crawling in ``data/chrome_profile`` was allowed this run.

        Why it exists at all: a copied login is a second device to a site. Measured 2026-09-26, the
        user's own weibo crawl answered while this tier's browser — planted from a copy of the same
        cookie file minutes earlier — was bounced to the login page. Proving a logged-in crawl on
        this machine therefore means crawling from the jar the site already knows, and only the user
        can authorise spending it.
        """
        import isolation_guard

        module = _live_conftest()
        target = tmp_path / 'live_profiles'
        monkeypatch.setattr(module, 'LIVE_PROFILE_ROOT', target)
        monkeypatch.setenv(isolation_guard.USER_PROFILE_ENV, '1')
        assert module.resolve_profile_root(True) == isolation_guard.user_profile_dir().resolve()
        monkeypatch.delenv(isolation_guard.USER_PROFILE_ENV)
        assert module.resolve_profile_root(False) == target.resolve()

    def test_the_refresh_question_is_asked_about_this_platforms_own_file(self, monkeypatch):
        """The tier asks the panel's question instead of holding a rule of its own, so a cookie the
        user re-took reaches the test profile the way the button makes it reach his — once, and
        about the right file: asking about another platform's cookie would plant a stranger's
        session into this browser.
        """
        from sessions import profiles

        module = _live_conftest()
        asked = []

        def answer(platform, path):
            asked.append((platform, path))
            return True

        monkeypatch.setattr(profiles, 'needs_refresh', answer)
        assert module.refresh_for_planting('weibo') is True
        assert asked == [('weibo', str(module.COOKIE_DIR / 'weibo_cookies.json'))], asked

    def test_weibo_is_asked_once_and_the_others_twice(self):
        module = _live_conftest()
        assert module.live_attempts('weibo') == 1, 'a retry asks the same refused endpoint with the same credential'
        assert module.live_attempts('zhihu') == 2 and module.live_attempts('xiaohongshu') == 2


#: The only outcomes the live tier may file as *skipped*, each with the precondition it names.
#: A skip is how a tier stops testing something while still reading green, and the closure run is
#: defined as "nothing skipped" — so the allowance is exhaustive: a platform with no saved cookie
#: (another machine without that login), no Chrome at all, one shared search whose posts all
#: report zero comments, and zhihu's designed day-by-day headless refusal, whose visible-window
#: sibling always runs. Anything the CRAWL answers gets asserted, not skipped.
_LIVE_SKIP_ALLOWANCE = {
    ('conftest.py', 'no saved cookies'),
    ('test_live_comments.py', 'no searched weibo post had comments'),
    ('test_live_zhihu.py', 'refused the headless session'),
    ('test_live_cookie_preflight.py', 'no saved cookies'),
    ('test_live_slow_crawl.py', 'no saved cookies'),
    # The 红果 comment harvest runs on the desktop: the player exe and mitmdump are
    # machines to have, like a browser is — their absence is an environment fact,
    # while anything the CRAWL answers (no rows, wrong drama, silence) stays red.
    ('test_live_hongguo_comments.py', '红果播放器未配置'),
    ('test_live_hongguo_comments.py', 'mitmproxy 未安装'),
}


class TestTheDeviceTierCanFailLoudly:
    """The device tier's worst failure mode is that it looks green without running.

    A machine whose chromedriver *starts and crashes* — measured here — makes every
    browser fixture skip, and `-m integration` prints "99 skipped" over a run that looks
    exactly like a passing one. The closure rule ("nothing deselected and nothing
    skipped") cannot be checked against a number that also means "this tier never ran",
    so the tier carries two switches an operator sets when the answer matters, and a probe
    that starts a real driver before the first case. These tests pin the switch's SHAPE:
    a name with no failing branch would be a flag that does nothing.
    """

    @staticmethod
    def _source() -> str:
        return (INTEGRATION_DIR / 'conftest.py').read_text(encoding='utf-8')

    @staticmethod
    def _policy() -> str:
        return (Path(__file__).resolve().parents[2] / 'device_policy.py').read_text(encoding='utf-8')

    def test_every_device_has_a_fail_loudly_switch(self):
        policy = self._policy()
        assert REQUIRE_BROWSER_ENV in policy
        assert REQUIRE_OLLAMA_ENV in policy
        assert REQUIRE_CATBUS_ENV in policy, 'the third device had a switch nobody validated'
        # The conftest must USE that one policy, not hold a second copy of the decision.
        source = self._source()
        assert 'from device_policy import' in source
        assert 'def unavailable(' not in source, 'the policy has two homes again — the copies will drift'
        # The CatBus contract case is the ONE real-manifest check in the suite; its skip must
        # be answerable by the switch rather than a bare pytest.skip. CI leaves it unset on
        # purpose (the adapter is a separate unpublished checkout), which is recorded in ci.yml.
        catbus = (INTEGRATION_DIR / 'test_catbus_adapter.py').read_text(encoding='utf-8')
        assert REQUIRE_CATBUS_ENV in catbus
        assert 'from device_policy import REQUIRE_CATBUS_ENV, unavailable' in catbus

    def test_the_probe_asks_for_a_device_only_when_the_run_selected_one(self):
        """A flag set by someone who selected no device case must not report Chrome as broken.

        Measured on this box: ``CRAWLER_REQUIRE_BROWSER=1 pytest tests/integration/test_weibo_crawler.py
        -m "unit or integration"`` — a 66-case file that drives a fake driver in under a second — came back
        with ``Chrome/chromedriver cannot start: SocketBlockedError`` for all 66. The session probe fires
        on the *flag*, not on what was selected, and AGENTS instructs overriding the marker filter to run
        one device case, so the documented path was the broken one. So drive the collection hook itself
        with both shapes of selection and read the answer, rather than trusting that it is consulted.
        """
        conftest = _integration_conftest()

        class _Item:
            def __init__(self, marker):
                self._marker = marker

            def get_closest_marker(self, name):
                return object() if self._marker == name else None

        conftest.pytest_collection_modifyitems([_Item(None), _Item(None)])
        assert conftest._selection['device_requested'] is False, 'a browser-free run must not probe Chrome'
        conftest.pytest_collection_modifyitems([_Item(None), _Item('integration')])
        assert conftest._selection['device_requested'] is True, 'a device case selected ⇒ the probe must run'
        conftest.pytest_collection_modifyitems([_Item('live_ollama')])
        assert conftest._selection['device_requested'] is True, 'the daemon tier counts too'

        # The two halves cannot drift: the fixture's guard reads exactly that flag.
        source = (INTEGRATION_DIR / 'conftest.py').read_text(encoding='utf-8')
        assert "_selection['device_requested'] and _flag(REQUIRE_BROWSER_ENV)" in source, (
            'the probe stopped consulting the selection — the flag alone would fire again'
        )

    def test_the_switch_actually_fails_instead_of_merely_being_named(self):
        source = self._policy()
        assert 'pytest.fail(' in source, 'a flag whose only branch skips is not a guarantee'
        # ``unavailable`` is the one place the decision is made; a second copy is how the
        # browser and the daemon would drift apart.
        assert source.count('def unavailable(') == 1
        assert source.count('pytest.skip(') == 1, 'the skip belongs inside `unavailable` only'

    def test_no_device_case_skips_on_a_driver_failure_by_itself(self):
        """A case that catches a driver failure and calls ``pytest.skip`` is the hole the session
        probe cannot cover: the probe proves Chrome started ONCE, and a launch that fails later (a
        profile the previous case still holds, a busy machine) skipped quietly while
        ``CRAWLER_REQUIRE_BROWSER`` was set — measured as ``1 skipped`` in a run that also printed
        ``191 passed``. Under the flag that is an error, so every such site must route through
        ``device_policy.unavailable``. Observed count is reported, so an empty scan cannot pass."""
        files = sorted(p for p in INTEGRATION_DIR.glob('*.py') if p.name != 'conftest.py')
        assert len(files) >= 15, f'expected the device tier files, found {len(files)}'
        quiet = [
            f'{path.name}:{node.lineno}'
            for path in files
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == 'skip'
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == 'pytest'
        ]
        assert quiet == [], f'device cases that can skip themselves: {quiet}'

    def test_the_policy_fails_when_asked_and_skips_otherwise(self, monkeypatch):
        """The behaviour, not just the words: a flag with no failing branch is documentation.

        The switch is set EXPLICITLY. Reading the ambient environment would make this case answer the
        machine, and a `Skipped` escaping a `raises` block that expected a failure is reported as a
        *skipped test* — the exact lie this file exists to prevent (measured on the first draft).
        """
        from device_policy import unavailable

        monkeypatch.setenv(REQUIRE_BROWSER_ENV, '1')
        with pytest.raises(pytest.fail.Exception):
            unavailable('no Chrome', REQUIRE_BROWSER_ENV)
        monkeypatch.delenv(REQUIRE_BROWSER_ENV, raising=False)
        with pytest.raises(pytest.skip.Exception):
            unavailable('no Chrome', REQUIRE_BROWSER_ENV)

    def test_the_probe_runs_before_any_device_case_and_only_on_request(self):
        """Autouse + session scope is what makes it a guarantee: a fixture somebody has to
        remember to ask for cannot stop a green-looking run, and a probe that always fires
        would slow down every developer who has no Chrome on purpose."""
        source = self._source()
        start = source.index('def the_device_the_tier_asked_for_really_starts')
        # The decorator sits directly above the definition.
        head = source[:start]
        decorator_line = [line for line in head.splitlines() if line.strip().startswith('@')][-1]
        assert 'autouse=True' in decorator_line and "scope='session'" in decorator_line, decorator_line
        assert 'WechatCrawler(' in source, 'the probe must START a driver, not read a path'

    def test_the_daemon_fixture_uses_the_same_gate(self):
        """The Ollama fixture had the identical silent-skip shape; routing it through
        ``unavailable`` is what keeps one rule in one place."""
        source = self._source()
        start = source.index('def ollama_host')
        body = source[start : source.index('def ollama_chat_model')]
        assert 'unavailable(' in body
        assert 'pytest.skip(' not in body

    def test_the_frontend_tier_has_the_same_switch_and_it_does_something(self, monkeypatch):
        """~43 modules ``skipif(node is None)``: a runner without node reports a passing suite in which
        no JS behaviour ran at all. The number "43 skipped" is indistinguishable from a tier that never
        existed, so the flag has to ABORT the session rather than be one more skip."""
        import node_runner
        from node_runner import REQUIRE_NODE_ENV, check_node_or_abort, node_required

        assert node_required({REQUIRE_NODE_ENV: '1'}) is True
        assert node_required({REQUIRE_NODE_ENV: 'off'}) is False
        assert node_required({}) is False
        # The quiet paths must stay quiet, or every developer without node is blocked.
        check_node_or_abort({})
        monkeypatch.setattr(node_runner, 'NODE', None)
        check_node_or_abort({})  # no node and nobody demanded the tier: skip as before
        with pytest.raises(Exception) as caught:
            check_node_or_abort({REQUIRE_NODE_ENV: '1'})
        assert REQUIRE_NODE_ENV in str(caught.value), str(caught.value)
        assert 'node' in str(caught.value).lower(), 'the message must name what is missing'

    def test_the_root_conftest_actually_asks_for_that_abort(self):
        """A gate nobody calls is a flag that does nothing — the shape pinned above for the devices."""
        source = (TESTS_DIR / 'conftest.py').read_text(encoding='utf-8')
        start = source.index('def pytest_configure')
        body = source[start : source.index('def pytest_sessionfinish')]
        assert 'check_node_or_abort()' in body
        assert 'from node_runner import check_node_or_abort' in source


class TestLiveTierSkipsAreEnumerated:
    """``pytest.skip`` inside the live tier is a coverage decision, so it is pinned by name.

    Two directions are checked: a NEW skip cannot be added without being listed here, and a
    listed allowance cannot outlive the skip it was made for (the same reason ``BODY_ROUTES``
    carries its own meta test — a stale whitelist is a door left open).
    """

    def _skips(self) -> list:
        found = []
        for path in sorted(LIVE_DIR.glob('*.py')):
            for lineno, line in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
                if 'pytest.skip(' in line or 'pytest.xfail(' in line:
                    found.append((path.name, lineno, line.strip()))
        return found

    def test_every_live_skip_names_a_listed_environment_precondition(self):
        offenders = [
            (name, lineno, text)
            for name, lineno, text in self._skips()
            if not any(name == listed and reason in text for listed, reason in _LIVE_SKIP_ALLOWANCE)
        ]
        assert not offenders, (
            f'a live case may only be skipped for a listed precondition; these name a crawl result '
            f'instead (assert the refusal, or add the precondition and its reason to the allowance): {offenders}'
        )

    def test_no_allowance_outlives_the_skip_it_was_made_for(self):
        """The other direction: a listed reason nobody uses any more is a door left standing open."""
        reported = self._skips()
        unused = sorted(
            f'{listed}: {reason}'
            for listed, reason in _LIVE_SKIP_ALLOWANCE
            if not any(name == listed and reason in text for name, _lineno, text in reported)
        )
        assert not unused, f'the allowance lists skips the tier no longer has, drop them: {unused}'


class TestClassScopedFixturesAreVersionProof:
    """The decorator order that pytest 9.2 silently stopped registering.

    ``pytest`` is unpinned in ``requirements.txt``, so CI installs whatever is newest: on
    2026-10-28 it moved from 9.1.1 to 9.2.0 in the middle of the day, and every fixture written
    ``@classmethod`` **above** ``@pytest.fixture`` stopped being registered — the tests errored at
    setup with ``fixture '<name>' not found``, which is what a docs-only commit's fast tier
    reported. Measured with both versions: ``@pytest.fixture`` first and ``@classmethod`` second
    passes on 9.1.1 and 9.2.0 alike (plain-method and module-level shapes also pass on both).
    This scan is the only thing that keeps a tidy-up from putting the old order back.
    """

    def test_no_fixture_is_decorated_with_classmethod_above_it(self):
        offenders = []
        for path in sorted(TESTS_DIR.rglob('*.py')):
            lines = path.read_text(encoding='utf-8').splitlines()
            for index, line in enumerate(lines[:-1]):
                if line.strip() == '@classmethod' and lines[index + 1].strip().startswith('@pytest.fixture'):
                    offenders.append(f'{path.relative_to(REPO_ROOT).as_posix()}:{index + 1}')
        assert not offenders, (
            'put @pytest.fixture above @classmethod (pytest 9.2 stops registering the other order): '
            + ', '.join(offenders)
        )
