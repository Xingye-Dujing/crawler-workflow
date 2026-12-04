"""The three-platform rules AGENTS.md states, as executable contracts.

The only honest way to prove a platform branch is to ask that branch for its answer, so every case here
passes a ``system`` argument instead of monkeypatching the running one: the Linux and macOS answers get
checked on the Windows box that wrote them. What this suite CANNOT do is start the app on Linux — this
machine has no Linux runtime (no docker, no WSL, by the user's decision), so a real Linux/macOS boot stays
an explicitly unverified surface, named as such in ``docs/agent_practices.md``.
"""

import ast
import io
import os
import re
import subprocess
import sys
from pathlib import Path

import capabilities.registry as capabilities
import pytest
from capabilities import requirements
from capabilities.registry import mode_blocker
from capabilities.requirements import REQUIREMENTS, machine_requirements, requirement_met
from core import machine, procs
from core.refs import MAX_FILENAME_BYTES, sanitize_filename
from frontend_catalogue import catalog_keys

from crawlers.core import browser
from engine.workflow import WorkflowEngine
from i18n import MESSAGES, t
from services.charts import tikz, visualizer
from services.charts.pdf import XELATEX_PATHS

pytestmark = pytest.mark.unit

#: Captured at import, before the suite-wide ``machine_has_a_browser`` pin replaces the attribute.
REAL_FIND_CHROME = machine.find_chrome

BACKEND = Path(__file__).resolve().parents[3] / 'backend'

#: Where a Windows spelling is a legitimate fact about Windows: the per-OS tables, the process reaper
# (whose Windows branch IS ``taskkill``), the harvest stack that only exists on a desktop, and the
# download blocklist that refuses to hand out an executable. ``i18n.py`` used to be in this list
# because a “没有 Chrome” sentence told the user to point 设置 at ``chrome.exe``; the name now comes
# from :func:`core.machine.chrome_executable_name`, so the catalogue holds no Windows artifact
# and the exemption would have been a lie — which is what
# :meth:`TestTheRuleHasTeeth.test_each_exempted_file_actually_holds_a_windows_artifact` exists to catch.
WINDOWS_TABLES = {
    Path('core/machine.py'),
    Path('core/procs.py'),
    Path('services/charts/pdf.py'),
    Path('crawlers/platforms/hongguo/harvest.py'),
    Path('crawlers/platforms/hongguo/player_ui.py'),
    Path('crawlers/platforms/hongguo/trust.py'),
    Path('services/exports/browser.py'),
}

#: Only the artifacts that actually break a Linux or macOS install. A bare drive letter is not in here:
# in source text ``KEEP:\s`` and ``C:\Program`` are the same three characters, and a scan that cries at
# every regex is a scan somebody switches off. Docstring prose is skipped by :func:`_code_lines`.
_WINDOWS_ARTIFACT = re.compile(
    r'Program Files|LOCALAPPDATA|PROGRAMFILES|taskkill|ctypes\.windll|winreg|os\.startfile|msvcrt|\.exe["\']'
)

_DOC_TRIPLE = re.compile('"""')


class _CdpRecorder:
    """A driver that remembers what it was told, so a CDP claim is read back rather than trusted.

    The disguise's whole product is two ``execute_cdp_cmd`` calls; asserting on their arguments is the
    only way to know which platform token and which user agent a session on THIS system would report.
    """

    def __init__(self, user_agent: str):
        self.user_agent = user_agent
        self.calls: list[tuple[str, dict]] = []

    def execute_script(self, _script: str) -> str:
        return self.user_agent

    def execute_cdp_cmd(self, name: str, params: dict) -> None:
        self.calls.append((name, params))

    def param_for(self, name: str) -> dict:
        matches = [params for called, params in self.calls if called == name]
        assert matches, f'the disguise never sent {name}: {[called for called, _ in self.calls]}'
        return matches[0]


def _code_lines(text: str) -> list[str]:
    """The lines of ``text`` that are not a comment and not inside a docstring, with trailing comments cut.

    Counting the module's own ``_DOC_TRIPLE`` per line and toggling is the whole trick; a line holding two
    of them (a one-line docstring) leaves the state where it found it, which is what a docstring on one
    line means. A trailing hash-comment is prose about the code — an inline note saying "never a global
    taskkill" must not read as a call to it.
    """
    lines = []
    inside = False
    for raw in text.splitlines():
        line = raw.strip()
        fences = len(_DOC_TRIPLE.findall(line))
        if fences % 2:
            inside = not inside
            continue
        if inside:
            continue
        code = line.split('#', 1)[0].strip() if not line.startswith('#') else ''
        if code:
            lines.append(code)
    return lines


def _backend_source(relative: str) -> str:
    return (BACKEND / relative).read_text(encoding='utf-8', errors='replace')


class TestTheRuleHasTeeth:
    """A rule nobody checks is a comment that everyone stops reading."""

    def test_no_product_module_hardcodes_windows_outside_the_platform_tables(self):
        offenders = []
        for path in sorted(BACKEND.rglob('*.py')):
            relative = path.relative_to(BACKEND)
            if path.name.startswith('test_') or relative in WINDOWS_TABLES or '__pycache__' in path.parts:
                continue
            for line in _code_lines(path.read_text(encoding='utf-8', errors='replace')):
                if _WINDOWS_ARTIFACT.search(line):
                    offenders.append(f'{relative}:{line[:90]}')
        assert offenders == [], 'Windows-only code outside the per-OS tables:\n' + '\n'.join(offenders)

    def test_the_reaper_command_is_written_down_exactly_once(self):
        """``taskkill`` belongs to :mod:`core.procs` alone — a general exemption is not a licence.

        The harvest module is on the table list because it genuinely talks to the Windows certificate
        store and finds the player window through ``ctypes.windll``. That says nothing about killing a
        process, and the inline ``taskkill /F /T /PID`` that used to sit inside its ``close()`` is
        precisely the hand-rolled reaper this module exists to prevent: off Windows it raises
        ``FileNotFoundError``, and the reaper module was born from one such raise being swallowed
        together with the line that marked a session dead."""
        reaper = (BACKEND / 'core' / 'procs.py').resolve()
        offenders = []
        for path in sorted(BACKEND.rglob('*.py')):
            if path.name.startswith('test_') or '__pycache__' in path.parts or path.resolve() == reaper:
                continue
            if any('taskkill' in line for line in _code_lines(path.read_text(encoding='utf-8', errors='replace'))):
                offenders.append(path.relative_to(BACKEND).as_posix())
        assert offenders == [], 'an inline reaper: ' + ', '.join(offenders)

    def test_the_scan_sees_a_windows_call_and_ignores_prose_about_one(self):
        # A guard that cannot fire is worse than no guard: it only claims the rule is checked.
        sample = 'x = 1\n"""\nUsed to run taskkill /F /IM chromedriver.exe here.\n"""\ny = ctypes.windll\n'
        assert 'Used to run taskkill' not in _code_lines(sample)
        assert any('ctypes.windll' in line for line in _code_lines(sample))

    def test_each_exempted_file_actually_holds_a_windows_artifact(self):
        # An exemption that exempts nothing is how an allowlist rots into a lie.
        for relative in WINDOWS_TABLES:
            path = BACKEND / relative
            assert path.is_file(), path
            assert _WINDOWS_ARTIFACT.search(path.read_text(encoding='utf-8')), relative


class TestSpawnedHelpersOpenNoWindow:
    """Every child this backend starts goes through :func:`core.procs.popen_kwargs`.

    ``windowsHide`` is not a ``Popen`` keyword at all (``TypeError``), and ``CREATE_NO_WINDOW`` exists
    only on Windows — which is why the answer is one helper that returns ``{}`` on POSIX and the flag
    here. A spawn site that skips it prints a black console window for every PDF compiled, every
    harvest proxy, every reaped browser, on a packaged server that has no console of its own.
    """

    _SPAWNS = ('run', 'Popen', 'check_output', 'check_call')

    def _spawn_calls(self, tree):
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            base = node.func.value
            if node.func.attr in self._SPAWNS and isinstance(base, ast.Name) and base.id == 'subprocess':
                yield node

    @staticmethod
    def _is_the_helper(value) -> bool:
        """``procs.popen_kwargs()`` from a caller; the bare ``popen_kwargs()`` inside its own module.

        The rule is WHERE the flag comes from, not how the caller spells it."""
        if not isinstance(value, ast.Call):
            return False
        func = value.func
        if isinstance(func, ast.Attribute):
            return func.attr == 'popen_kwargs'
        return isinstance(func, ast.Name) and func.id == 'popen_kwargs'

    def _uses_the_helper(self, node) -> bool:
        return any(
            isinstance(kw, ast.keyword) and kw.arg is None and self._is_the_helper(kw.value) for kw in node.keywords
        )

    def test_every_backend_spawn_site_hides_its_console(self):
        offenders = []
        for path in sorted(BACKEND.rglob('*.py')):
            if path.name.startswith('test_') or '__pycache__' in path.parts:
                continue
            tree = ast.parse(path.read_text(encoding='utf-8'))
            offenders.extend(
                f'{path.relative_to(BACKEND).as_posix()}:{node.lineno}'
                for node in self._spawn_calls(tree)
                if not self._uses_the_helper(node)
            )
        assert offenders == [], 'started without procs.popen_kwargs(): ' + ', '.join(offenders)

    def test_the_gate_notices_a_site_that_forgets_the_helper(self):
        """A scan that matches nothing reports a green rule nobody wrote."""
        node = next(self._spawn_calls(ast.parse('import subprocess\nsubprocess.run(["x"], capture_output=True)\n')))
        assert self._uses_the_helper(node) is False
        starred = next(
            self._spawn_calls(
                ast.parse('import subprocess\nfrom core import procs\nsubprocess.run(["x"], **procs.popen_kwargs())\n')
            )
        )
        assert self._uses_the_helper(starred) is True


class TestThePlatformTablesAreComplete:
    def test_every_remedy_key_exists_in_both_languages_and_needs_no_arguments(self):
        for prefix in machine.REMEDY_PREFIXES:
            for system in machine.REMEDY_PLATFORMS:
                key = machine.remedy_key(prefix, system)
                for lang, table in MESSAGES.items():
                    text = table.get(key)
                    assert text and text != key, f'{lang} has no remedy for {key}'
                    assert '{' not in text, f'{key} in {lang} carries an unfilled slot'

    def test_the_three_platforms_are_told_to_install_three_different_things(self):
        answers = {system: machine.remedy('deps.xelatex', system) for system in machine.REMEDY_PLATFORMS}
        assert len(set(answers.values())) == 3, answers
        assert 'MiKTeX' in answers['win32']
        assert 'texlive-xetex' in answers['linux']
        assert 'MacTeX' in answers['darwin']

    def test_every_table_is_indexed_by_exactly_the_three_platforms(self):
        for name, table in (
            ('CHROME_PATHS', machine.CHROME_PATHS),
            ('CHROME_PATH_NAMES', machine.CHROME_PATH_NAMES),
            ('NAVIGATOR_PLATFORMS', machine.NAVIGATOR_PLATFORMS),
            ('XELATEX_PATHS', XELATEX_PATHS),
            ('CTEX_FONTSET', tikz.CTEX_FONTSET),
            ('CJK_FAMILY', tikz.CJK_FAMILY),
            ('REQUIREMENT_LABELS', requirements.REQUIREMENT_LABELS),
        ):
            assert set(table) == set(machine.REMEDY_PLATFORMS) or name == 'REQUIREMENT_LABELS', name
        assert set(requirements.REQUIREMENT_LABELS) == set(REQUIREMENTS)

    def test_the_headless_disguise_reports_the_platform_it_is_running_on(self, monkeypatch):
        """``Win32`` is what a real Windows Chrome says — and only what a Windows Chrome says.

        The disguise reads the UA back off this very browser and strips the ``HeadlessChrome`` token,
        so on a Linux server the UA keeps ``X1; Linux x86_64`` while a hardcoded ``Win32`` override
        would answer the platform half differently. #148's measurement is that an invented value is
        *itself* the tell, so this asserts the CDP call the product actually makes — not just the
        table it reads.
        """
        answers = {system: machine.navigator_platform(system) for system in machine.REMEDY_PLATFORMS}
        assert answers == {'win32': 'Win32', 'linux': 'Linux x86_64', 'darwin': 'MacIntel'}, answers
        assert len(set(answers.values())) == 3, 'three systems, one value: the table is decoration'
        monkeypatch.setattr(machine.sys, 'platform', 'linux')
        recorder = _CdpRecorder(
            'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 HeadlessChrome/148.0.0.0 Safari/537.36'
        )
        browser.disguise_headless(recorder, recorder.user_agent)
        override = recorder.param_for('Network.setUserAgentOverride')
        assert override['platform'] == 'Linux x86_64', recorder.calls
        assert 'HeadlessChrome' not in override['userAgent'], 'the UA half is the reason this exists'

    def test_a_platform_that_keeps_no_device_is_the_one_the_matrix_calls_anonymous(self):
        """Two facts describe one thing, and the factory and the panel read different ones.

        ``needs_profile = False`` says "this platform has no kept device"; a mode with
        ``needs_session`` True says the opposite. A platform that flipped one and not the other would
        either build a directory nobody uses or promise the panel a session nobody keeps — so the two
        are asserted together, and the set is pinned by name so a second subject arrives deliberately.
        """
        from crawlers import crawler_class

        flagged = []
        for cap in capabilities.CAPABILITIES:
            cls = crawler_class(cap.platform)
            if cls is None or getattr(cls, 'needs_profile', True):
                continue
            flagged.append(cap.platform)
            promised = [mode.key for mode in cap.modes if mode.needs_session]
            assert promised == [], f'{cap.platform} keeps no profile but the matrix promises a session in {promised}'
        assert flagged == ['hongguo'], flagged

    def test_a_missing_chrome_is_named_by_the_executable_this_system_has(self, monkeypatch):
        """The remedy inside a “没有 Chrome” sentence is the running OS's own file name.

        Telling a Linux user to point 设置 at ``chrome.exe`` is a refusal nobody can act on, and the
        zh/en parity check cannot see it because both languages said the same Windows thing — the
        fourth shape of "a computed key nobody enumerated".
        """
        for system, expected in (('win32', 'chrome.exe'), ('linux', 'google-chrome'), ('darwin', 'google-chrome')):
            assert machine.chrome_executable_name(system) == expected, system
        monkeypatch.setattr(machine.sys, 'platform', 'linux')
        message = t('crawl.chromeMissing', browser=machine.chrome_executable_name())
        assert 'chrome.exe' not in message and 'google-chrome' in message

    def test_a_linux_folder_hint_never_carries_the_hosts_separator(self):
        """The table answers for the TARGET OS; on Windows os.sep used to append a backslash to
        a POSIX path and hand zenity an invalid filename."""
        commands = machine.folder_dialog_commands('/home/user', title='pick', system='linux')
        zenity = next(command for command in commands if command[0] == 'zenity')
        assert zenity[zenity.index('--filename') + 1] == '/home/user/'

    def test_platform_name_normalizes_the_spellings_python_actually_reports(self):
        assert machine.platform_name('linux5') == 'linux'
        assert machine.platform_name('darwin23.4') == 'darwin'
        assert machine.platform_name('cygwin') == 'win32'
        assert machine.is_windows('darwin') is False
        assert machine.is_windows('win32') is True


class TestChromeDiscoveryPerPlatform:
    @pytest.fixture(autouse=True)
    def _real_probe(self, monkeypatch):
        # ``tests/conftest.py`` pins ``find_chrome`` so no crawler case depends on this box's browsers.
        # These cases ARE about that probe, so they put the real one back.
        monkeypatch.setattr(machine, 'find_chrome', REAL_FIND_CHROME)

    def test_linux_offers_the_paths_a_server_actually_has(self):
        found = machine.chrome_candidate_paths('linux', {'PATH': '/usr/bin:/snap/bin'})
        assert '/usr/bin/google-chrome' in found
        assert '/snap/bin/chromium' in found, 'a snap install is Ubuntu packaging'
        assert not any('chrome.exe' in path for path in found)

    def test_macos_offers_the_app_bundle_in_posix_shape_even_asked_from_windows(self):
        found = machine.chrome_candidate_paths('darwin', {'PATH': '/usr/bin', 'HOME': '/Users/someone'})
        assert '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' in found
        assert '/Users/someone/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' in found
        assert all('\\' not in path for path in found), 'a POSIX answer must not borrow the host separators'

    def test_windows_still_builds_the_windows_spelling_from_its_roots(self):
        found = machine.chrome_candidate_paths('win32', {'PROGRAMFILES': 'C:\\Program Files', 'PATH': ''})
        assert 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe' in found

    def test_an_explicit_variable_is_answered_before_any_root(self):
        found = machine.chrome_candidate_paths('linux', {'CHROME_BIN': '/opt/chrome', 'PATH': '/usr/bin'})
        assert found[0] == '/opt/chrome', 'the image exports CHROME_BIN for a reason'

    def test_only_a_file_that_exists_is_an_answer(self, tmp_path):
        real = tmp_path / 'chromium'
        real.write_bytes(b'MZ')
        os.chmod(real, 0o755)
        found = machine.chrome_candidates({'CHROME_BIN': str(real), 'PATH': str(tmp_path)}, 'linux')
        assert found[0] == str(real)
        absent = str(tmp_path / 'absent')
        assert absent not in machine.chrome_candidates({'CHROME_BIN': absent, 'PATH': ''}, 'linux')

    @pytest.mark.skipif(os.name == 'nt', reason='the executable bit is a POSIX fact')
    def test_a_file_that_is_not_executable_is_refused_rather_than_launched(self, tmp_path):
        real = tmp_path / 'chromium'
        real.write_bytes(b'MZ')
        os.chmod(real, 0o600)
        assert str(real) not in machine.chrome_candidates({'CHROME_BIN': str(real), 'PATH': ''}, 'linux')

    def test_a_typo_names_itself_on_every_platform(self, tmp_path, monkeypatch):
        monkeypatch.setenv('CIXI_COMPONENT_SOURCE', 'system')
        real = tmp_path / 'chrome'
        real.write_bytes(b'MZ')
        os.chmod(real, 0o755)
        assert machine.find_chrome('', {'CHROME_BIN': str(real), 'PATH': ''}, 'linux') == str(real)
        assert machine.find_chrome(str(tmp_path / 'nope'), {'PATH': ''}, 'linux') == ''
        assert machine.find_chrome(str(tmp_path / 'nope'), {'PATH': ''}, 'darwin') == ''


class TestNodeAndCatbusDiscoveryPerPlatform:
    """The second crawl backend is two machine-level facts, so it is looked up like Chrome is.

    A cloud server installs Node from a distro package and CatBus with npm into a prefix nobody
    exports; the desktop build ships neither. Both answers have to come from one table per OS, or
    “没有 CatBus” and “CatBus 坏了” become the same message.
    """

    def test_linux_offers_the_runtimes_a_server_actually_has(self):
        found = machine.node_candidate_paths('linux', {'PATH': '/usr/bin:/usr/local/bin'})
        assert '/usr/bin/node' in found
        assert '/usr/local/bin/node' in found, 'a nodesource install lands here'
        assert not any('node.exe' in path for path in found), 'a Linux answer has no Windows suffix'

    def test_macos_and_linux_answers_stay_in_the_targets_separators(self):
        for system in ('linux', 'darwin'):
            found = machine.node_candidate_paths(system, {'PATH': '/usr/local/bin'})
            assert all('\\' not in path for path in found), f'{system} must not borrow the host separators'

    def test_windows_still_builds_the_windows_spelling_from_its_roots(self):
        found = machine.node_candidate_paths('win32', {'PROGRAMFILES': 'C:\\Program Files', 'PATH': ''})
        assert 'C:\\Program Files\\nodejs\\node.exe' in found

    def test_an_explicit_node_variable_is_answered_before_any_root(self):
        found = machine.node_candidate_paths('linux', {'NODE_BIN': '/opt/nvm/v24/bin/node', 'PATH': '/usr/bin'})
        assert found[0] == '/opt/nvm/v24/bin/node', 'an nvm install is not findable any other way'

    def test_linux_offers_the_npm_roots_a_cloud_box_installs_into(self):
        env = {'PATH': '/opt/node/bin:/usr/bin', 'HOME': '/srv/cixi'}
        found = machine.catbus_candidate_paths('linux', env)
        tail = f'{machine.CATBUS_PACKAGE}/' + '/'.join(machine.CATBUS_ENTRY)
        assert f'/usr/local/lib/node_modules/{tail}' in found, 'the npm default prefix'
        assert f'/srv/cixi/.npm-global/lib/node_modules/{tail}' in found, (
            'a prefix-less npm install is the unprivileged answer'
        )
        assert f'/opt/node/lib/node_modules/{tail}' in found, 'a PATH entry /opt/node/bin points one level up'
        assert not any('\\' in path for path in found)

    def test_a_source_checkout_is_named_by_its_root_not_its_file(self):
        found = machine.catbus_candidate_paths('linux', {'CATBUS_HOME': '/srv/catbus', 'PATH': ''})
        assert '/srv/catbus/dist/integrations/crawler-workflow/cli.js' in found

    def test_typescript_source_is_answered_with_the_build_it_belongs_to(self):
        """Pointing the box at ``src/.../cli.ts`` is what a developer naturally does, and Node
        cannot run it: type stripping leaves the ``./errors.js`` imports unrewritten. The twin is
        the answer, in the TARGET's separators, and only the last ``src`` segment is rewritten —
        a checkout may itself sit under a directory called ``src``."""
        assert (
            machine.catbus_source_twin('F:\\catbus-0.2.1\\src\\integrations\\crawler-workflow\\cli.ts', 'win32')
            == 'F:\\catbus-0.2.1\\dist\\integrations\\crawler-workflow\\cli.js'
        )
        assert (
            machine.catbus_source_twin('/home/u/src/catbus/src/x/cli.ts', 'linux') == '/home/u/src/catbus/dist/x/cli.js'
        )
        assert machine.catbus_source_twin('/srv/catbus/cli.mts', 'darwin') == '/srv/catbus/cli.mjs'
        assert machine.catbus_source_twin('/srv/catbus/cli.js', 'linux') == ''
        assert machine.catbus_entry_at('/srv/catbus/src/x/cli.ts', 'linux') == '/srv/catbus/dist/x/cli.js'

    def test_typescript_source_is_never_a_runnable_entry(self, tmp_path):
        """On Windows “any file is a program” waved ``cli.ts`` through, and the probe then died
        with ``ERR_MODULE_NOT_FOUND`` naming a file the user never mentioned. Source is a named
        state (“build it”), never an entry, whatever the host thinks about executables."""
        source = tmp_path / 'cli.ts'
        source.write_text('export {};\n', encoding='utf-8')
        assert not machine.catbus_entry_usable(str(source))
        assert machine.find_catbus_cli(str(source), {'PATH': ''}, 'linux') == ''

    def test_a_built_twin_makes_the_source_path_work_as_typed(self, tmp_path):
        src = tmp_path / 'src' / 'integrations' / 'cli.ts'
        src.parent.mkdir(parents=True)
        src.write_text('export {};\n', encoding='utf-8')
        built = tmp_path / 'dist' / 'integrations' / 'cli.js'
        built.parent.mkdir(parents=True)
        built.write_text('// catbus\n', encoding='utf-8')
        assert machine.find_catbus_cli(str(src), {'PATH': ''}) == str(built)

    def test_macos_offers_the_homebrew_prefix_and_windows_the_appdata_one(self):
        mac = machine.catbus_candidate_paths('darwin', {'PATH': '/opt/homebrew/bin'})
        assert '/opt/homebrew/lib/node_modules/catbus-cli/dist/integrations/crawler-workflow/cli.js' in mac
        assert all('\\' not in path for path in mac)
        win = machine.catbus_candidate_paths('win32', {'APPDATA': 'C:\\Users\\l\\AppData\\Roaming', 'PATH': ''})
        assert 'C:\\Users\\l\\AppData\\Roaming\\npm\\node_modules\\catbus-cli\\dist' in '\\'.join(win)

    def test_only_a_file_that_exists_is_an_answer(self, tmp_path):
        real = tmp_path / 'cli.js'
        real.write_text('// catbus\n', encoding='utf-8')
        found = machine.catbus_candidates({'CIXI_CATBUS_CLI': str(real), 'PATH': str(tmp_path)}, 'linux')
        assert found[0] == str(real)
        assert machine.find_node('/nope/node', {'PATH': ''}, 'linux') == '', 'a typo names itself'
        assert machine.find_catbus_cli('/nope/cli.js', {'PATH': ''}, 'darwin') == ''

    @pytest.mark.skipif(os.name == 'nt', reason='the executable bit is a POSIX fact')
    def test_an_entry_without_the_executable_bit_is_refused_rather_than_run(self, tmp_path):
        real = tmp_path / 'node'
        real.write_bytes(b'#!/bin/sh\n')
        os.chmod(real, 0o600)
        assert str(real) not in machine.node_candidates({'NODE_BIN': str(real), 'PATH': ''}, 'linux')

    def test_a_script_entry_is_read_not_run(self, tmp_path):
        """npm and git both install ``cli.js`` as mode 644, and demanding ``+x`` made the second
        backend disappear on every POSIX box — silently, because "no CatBus" is a verdict, not an
        error. A file Node *reads* only has to be readable; the rule is about what the file is."""
        script = tmp_path / 'cli.js'
        script.write_text('// catbus\n', encoding='utf-8')
        os.chmod(script, 0o644)
        assert machine.catbus_entry_usable(str(script))
        assert machine.catbus_candidates({'CIXI_CATBUS_CLI': str(script), 'PATH': ''}, 'linux') == [str(script)]

    @pytest.mark.skipif(os.name == 'nt', reason='the executable bit is a POSIX fact')
    def test_a_wrapper_entry_still_has_to_be_runnable(self, tmp_path):
        """No script suffix means the bridge spawns it directly, so its mode really is the answer."""
        wrapper = tmp_path / 'catbus'
        wrapper.write_bytes(b'#!/bin/sh\n')
        os.chmod(wrapper, 0o644)
        assert machine.find_catbus_cli(str(wrapper), {'PATH': ''}, 'linux') == ''

    def test_installer_mode_never_asks_the_machines_discovery_tables(self, tmp_path, monkeypatch):
        """安装器安装的 must not fall back to the machine's PATH/npm roots.

        The launcher exports exactly the components the installer put down; everything else on
        the box belongs to 本机 and was deliberately not chosen. The fallback tables are booby
        trapped: asking them at all fails the case, rather than relying on a search that happens
        to come back empty on this runner.
        """
        components = tmp_path / 'components'
        components.mkdir()
        (tmp_path / 'install-manifest.json').write_text('{"schema":1,"components":{}}', encoding='utf-8')
        chrome = components / 'chrome'
        chrome.write_bytes(b'MZ')
        os.chmod(chrome, 0o755)
        node = components / 'node'
        node.write_bytes(b'MZ')
        os.chmod(node, 0o755)
        cli = components / 'cli.js'
        cli.write_text('// catbus\n', encoding='utf-8')
        for name in ('CHROME_PATH', 'CHROME_BIN', 'CIXI_NODE_BIN', 'NODE_BIN', 'CIXI_CATBUS_CLI', 'CATBUS_CLI'):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(machine, 'find_chrome', REAL_FIND_CHROME)
        monkeypatch.setenv('CIXI_COMPONENT_SOURCE', 'bundled')
        monkeypatch.setenv('CIXI_COMPONENTS_DIR', str(components))
        for name in ('chrome_candidates', 'node_candidates', 'catbus_candidates'):

            def refuse(*args, _name=name, **kwargs):
                pytest.fail(f'{_name} was consulted')

            monkeypatch.setattr(machine, name, refuse)
        assert machine.find_chrome('', {'PATH': '/usr/bin'}, 'linux') == ''
        assert machine.find_node('', {'PATH': '/usr/bin'}, 'linux') == ''
        assert machine.find_catbus_cli('', {'PATH': '/usr/bin', 'HOME': '/srv'}, 'linux') == ''
        # The exported (installer-owned) paths are the only answers in this mode.
        assert machine.find_chrome('', {'CHROME_BIN': str(chrome), 'PATH': ''}, 'linux') == str(chrome)
        assert machine.find_node('', {'NODE_BIN': str(node), 'PATH': ''}, 'linux') == str(node)
        assert machine.find_catbus_cli('', {'CIXI_CATBUS_CLI': str(cli), 'PATH': ''}, 'linux') == str(cli)
        # An env variable is not a permission: a path outside the component tree is still 本机.
        outside = tmp_path.parent / 'outside-chrome'
        outside.write_bytes(b'MZ')
        os.chmod(outside, 0o755)
        assert machine.find_chrome('', {'CHROME_BIN': str(outside), 'PATH': ''}, 'linux') == ''
        assert not machine.inside_installer_components(str(components) + '-evil')

    def test_no_installer_manifest_means_the_machine_tables(self, tmp_path, monkeypatch):
        """Portable zip / source / cloud: no manifest, so 'bundled' must not refuse the machine copy."""
        chrome = tmp_path / 'chrome'
        chrome.write_bytes(b'MZ')
        os.chmod(chrome, 0o755)
        monkeypatch.setattr(machine, 'find_chrome', REAL_FIND_CHROME)
        monkeypatch.setenv('CIXI_COMPONENT_SOURCE', 'bundled')
        monkeypatch.setenv('CIXI_COMPONENTS_DIR', str(tmp_path / 'components'))
        monkeypatch.delenv('CHROME_PATH', raising=False)
        monkeypatch.delenv('CHROME_BIN', raising=False)
        assert machine.installer_components_only() is False
        assert machine.find_chrome('', {'CHROME_BIN': str(chrome), 'PATH': ''}, 'linux') == str(chrome)

    def test_installer_manifest_outranks_a_stale_export(self, tmp_path, monkeypatch):
        """The manifest is the current installed record; an old export cannot shadow it."""
        from services.components.manifest import Manifest

        install = tmp_path
        components = install / 'components'
        current_dir = components / 'chrome' / '2.0'
        current = current_dir / machine.component_payload_path('chrome')
        current.parent.mkdir(parents=True)
        current.write_bytes(b'MZ')
        os.chmod(current, 0o755)
        stale_dir = components / 'chrome' / '1.0'
        stale = stale_dir / machine.component_payload_path('chrome')
        stale.parent.mkdir(parents=True)
        stale.write_bytes(b'MZ')
        os.chmod(stale, 0o755)
        manifest = Manifest(install)
        manifest.record('chrome', '2.0', current_dir, 'a' * 64, 'https://example.com')
        manifest.save()
        monkeypatch.setattr(machine, 'find_chrome', REAL_FIND_CHROME)
        monkeypatch.setenv('CIXI_COMPONENT_SOURCE', 'bundled')
        monkeypatch.setenv('CIXI_COMPONENTS_DIR', str(components))
        assert machine.find_chrome('', {'CHROME_PATH': str(stale), 'PATH': ''}, 'linux') == str(current)

    def test_the_version_floors_are_catbus_engines_translated(self):
        assert machine.node_version_supported('v24.21.0')
        assert machine.node_version_supported('v26.0.0')
        assert machine.node_version_supported('v31.0.0'), '>=26 is open-ended'
        assert machine.node_version_supported('22.22.2')
        assert not machine.node_version_supported('v22.22.1'), 'the floor is a patch level, not a major'
        assert not machine.node_version_supported('v18.20.4'), 'Node 18 is outside the range'
        # ``^22.22.2 || ^24.15.0`` are major-bound: an even release between them is newer than the
        # first floor and supported by neither, and ``any(v >= floor)`` would wave it through.
        assert not machine.node_version_supported('v23.11.0'), '23.x is in no caret range'
        assert not machine.node_version_supported('v25.1.0'), '25.x is in no caret range'
        assert not machine.node_version_supported('v24.14.9'), 'the 24 range starts at 24.15.0'
        assert not machine.node_version_supported(''), 'an unreadable answer is not evidence of a new runtime'
        assert not machine.node_version_supported('v24')


class TestTheMatplotlibFontStackHoldsEachOsNames:
    @pytest.fixture(autouse=True)
    def _fresh_caches(self):
        # Import matplotlib with the REAL font manager before any test installs a fake. ``matplotlib.text``
        # binds ``fontManager`` at import time, so a fake present during the first ``import pyplot`` would
        # stay bound to that fake for the whole process and every later chart would fail to find a font.
        visualizer._pyplot()
        visualizer.cjk_font.cache_clear()
        visualizer._warn_missing_cjk_font.cache_clear()
        yield
        visualizer.cjk_font.cache_clear()
        visualizer._warn_missing_cjk_font.cache_clear()

    def test_the_names_a_linux_or_mac_install_registers_are_asked_for(self):
        for family in ('Noto Sans CJK SC', 'WenQuanYi Zen Hei', 'PingFang SC', 'Source Han Sans SC'):
            assert family in visualizer.FONT_STACK, family

    def test_the_windows_names_stay_first_so_a_desktop_answer_does_not_move(self):
        assert visualizer.FONT_STACK[:2] == ['SimHei', 'Microsoft YaHei']

    def test_the_warning_offers_this_platforms_remedy(self, monkeypatch, caplog):
        class Manager:
            def findfont(self, family, fallback_to_default=True):
                raise ValueError('absent')

        monkeypatch.setattr('matplotlib.font_manager.fontManager', Manager())
        monkeypatch.setattr(machine, 'platform_name', lambda system=None: 'linux')
        visualizer._pyplot()
        text = ' '.join(record.message for record in caplog.records)
        assert 'fonts-noto-cjk' in text, 'a Linux box must not be told to install a Windows font'


class TestThePaperFontSetFollowsTheMachine:
    def test_the_ctex_option_is_empty_on_windows_and_named_elsewhere(self):
        assert tikz.ctex_options('win32') == ''
        assert tikz.ctex_options('linux') == 'fontset=fandol'
        assert tikz.ctex_options('darwin') == 'fontset=macnew'

    def test_the_package_line_carries_the_option(self):
        assert tikz._packages('win32').splitlines()[0] == '\\usepackage{ctex}'
        assert tikz._packages('linux').splitlines()[0] == '\\usepackage[fontset=fandol]{ctex}'

    def test_windows_keeps_the_measured_fangsong_lines(self, monkeypatch):
        # 26/26 figures and tables compiled with exactly these three lines on MiKTeX (A19), so the Windows
        # branch is pinned rather than trusted to still say what it said.
        monkeypatch.setattr(machine, 'platform_name', lambda system=None: 'win32')
        assert r'\setCJKmainfont[scale=0.95,AutoFakeBold=2.0]{FangSong}' in tikz.paper_preamble()

    def test_a_paper_asked_for_off_windows_names_no_font_that_is_not_there(self, monkeypatch):
        monkeypatch.setattr(machine, 'platform_name', lambda system=None: 'linux')
        preamble = tikz.paper_preamble()
        code = '\n'.join(line for line in preamble.splitlines() if not line.startswith('%'))
        assert '\\setCJKmainfont' not in code, 'FangSong is not installed on a Linux TeX Live'
        assert '\\usepackage[fontset=fandol]{ctex}' in preamble
        assert '仿宋' in preamble, 'the source says what it did and why'

    def test_the_pasted_hint_says_what_this_machine_used(self, monkeypatch):
        monkeypatch.setattr(machine, 'platform_name', lambda system=None: 'darwin')
        head = tikz.LatexChartService._standalone_head('图', 'bar', 't', 'c')
        assert 'fontset=macnew' in head
        assert 'Songti SC' in head


class TestTheDeployFilesSayWhatTheCodeReads:
    """A deploy knob nothing reads is worse than no knob: the image looks configured and is not."""

    #: Variables the INTERPRETER or the OS reads, so no line of this program names them: `PYTHONUTF8`
    # decides the default stream encoding and `LANG` decides that and the locale's collation. A check that
    # called these "unread" would be a check that punishes the correct fix for the ASCII-console bug.
    INTERPRETER_VARS = ('LANG', 'PYTHONUTF8', 'PATH', 'HOME')

    def test_every_environment_variable_the_image_exports_is_one_the_code_asks_for(self):
        root = BACKEND.parent
        image = (root / 'deploy' / 'Dockerfile').read_text(encoding='utf-8')
        declared = set(re.findall(r'^ENV\s+([A-Z_][A-Z0-9_]*)', image, re.MULTILINE))
        sources = '\n'.join(
            path.read_text(encoding='utf-8', errors='replace')
            for path in [BACKEND / 'core' / 'config.py', BACKEND / 'app.py', BACKEND / 'core' / 'machine.py']
        )
        unread = sorted(name for name in declared if f"'{name}'" not in sources and name not in self.INTERPRETER_VARS)
        assert unread == [], f'the image exports variables no code reads: {unread}'
        assert 'CIXI_DRIVER_PATH' in declared, 'the driver path knob is named CIXI_DRIVER_PATH, not CHROMEDRIVER_PATH'

    def test_the_compose_file_builds_a_dockerfile_that_exists(self):
        """The image moved under ``deploy/``; a compose file still naming the old path builds nothing."""
        root = BACKEND.parent
        compose = (root / 'docker-compose.yml').read_text(encoding='utf-8')
        match = re.search(r'^\s*dockerfile:\s*(\S+)', compose, re.MULTILINE)
        assert match, 'docker-compose.yml no longer names a dockerfile'
        assert (root / match.group(1)).is_file(), f'compose builds {match.group(1)}, which is not in the checkout'

    def test_the_windows_only_optional_packages_are_marked(self):
        # ``uiautomation`` is a comtypes-based Windows sdist: unmarked, `pip install -r
        # requirements-optional.txt` was a Windows-only command on a project that deploys to Linux.
        # The Hongguo pair lives in its own tool file because mitmproxy pins h11 below the app's.
        root = BACKEND.parent
        rows = []
        for name in ('requirements-optional.txt', 'desktop/requirements-hongguo.txt'):
            rows.extend((root / name).read_text(encoding='utf-8').splitlines())
        for name in ('mitmproxy', 'uiautomation'):
            line = next((row for row in rows if row.strip().startswith(name)), '')
            assert 'sys_platform == "win32"' in line, f'{name} must be Windows-marked: {line}'


class TestAFileNameLimitIsBytesNotCharacters:
    def test_a_chinese_name_is_cut_by_its_utf8_length(self):
        # 100 Chinese characters are ~300 UTF-8 bytes: inside a Windows character cap, over ext4's NAME_MAX.
        safe = sanitize_filename('数' * 300)
        assert len(safe.encode('utf-8')) <= MAX_FILENAME_BYTES
        assert safe, 'a cap that empties the name is not a cap'

    def test_the_extension_survives_a_byte_cut(self):
        safe = sanitize_filename('标' * 200 + '.csv')
        assert safe.endswith('.csv')
        assert len(safe.encode('utf-8')) <= MAX_FILENAME_BYTES

    def test_an_ascii_name_under_the_character_cap_is_untouched(self):
        assert sanitize_filename('report.csv') == 'report.csv'

    def test_a_cut_never_splits_a_character_in_half(self):
        name = sanitize_filename('中' * 300)
        assert len(name.encode('utf-8')) <= MAX_FILENAME_BYTES
        assert name.encode('utf-8').decode('utf-8') == name

    def test_the_byte_cap_binds_before_the_character_cap_for_chinese(self):
        # The character cap alone would let a 100-glyph Chinese name through, and 300 bytes is over NAME_MAX.
        assert len(('数' * 100).encode('utf-8')) > MAX_FILENAME_BYTES


class TestReapingABrowserWorksWhereTaskkillDoesNot:
    def test_the_windows_answer_is_the_tree_kill_it_was(self):
        assert procs.reap_command(4321, 'win32') == ['taskkill', '/F', '/T', '/PID', '4321']

    def test_posix_asks_for_no_taskkill(self):
        assert procs.reap_command(4321, 'linux') == []

    def test_a_spawned_helper_gets_no_console_window_only_where_there_are_windows(self):
        # The CatBus backend starts Node once per comment link. ``CREATE_NO_WINDOW`` exists only in
        # Windows' subprocess module, so asking for it unconditionally is a Linux TypeError — and
        # asking never is a Windows user watching a black window flash per link.
        if os.name == 'nt':
            assert procs.popen_kwargs('win32') == {'creationflags': 0x08000000}
        else:
            # The constant does not exist in a POSIX interpreter; asking for the Windows answer
            # here would demand a keyword the product deliberately never passes off Windows.
            assert procs.popen_kwargs('win32') == {}
        assert procs.popen_kwargs('linux') == {}
        assert procs.popen_kwargs('darwin') == {}

    def test_windows_stops_the_whole_tree_in_one_command(self, monkeypatch):
        calls = []

        class Result:
            returncode = 0
            stdout = b''
            stderr = b''

        def fake_run(command, **_kwargs):
            calls.append(command)
            return Result()

        monkeypatch.setattr(procs.subprocess, 'run', fake_run)
        assert procs.reap_process(4321, 'win32') == (True, '')
        assert calls == [['taskkill', '/F', '/T', '/PID', '4321']]

    def test_linux_children_go_before_the_driver_that_spawned_them(self, tmp_path, monkeypatch):
        root = tmp_path / 'proc'
        for pid, ppid in ((4321, 1), (5001, 4321), (5002, 4321), (9999, 7)):
            directory = root / str(pid)
            directory.mkdir(parents=True)
            (directory / 'stat').write_text(f'{pid} (chrome) S {ppid} 0 0', encoding='utf-8')
        killed = []
        monkeypatch.setattr(procs.os, 'kill', lambda pid, _signal: killed.append(pid))
        stopped, reason = procs.reap_process(4321, 'linux', str(root))
        assert stopped and reason == ''
        assert set(killed[:-1]) == {5001, 5002}, 'both browsers are killed, in whatever order /proc lists them'
        assert killed[-1] == 4321, 'the parent must not outlive the browsers it started'

    def test_macos_children_come_from_ps_because_there_is_no_proc(self, monkeypatch):
        """macOS publishes the tree through ``ps``; answering ``[]`` left Chrome holding the profile.

        The module used to return an empty child list on macOS, so ``reap_process`` killed the DRIVER
        alone and Chrome kept running with ``chrome_profile/<platform>/<account>`` open — every later
        run on that account then waited out ``PROFILE_LOCK_TIMEOUT`` on a lock nobody was using. The
        ``/proc`` root is irrelevant there, which is why it is passed pointing nowhere.
        """
        output = b'  1     0\n4321     1\n5001  4321\n5002  4321\n9999     7\n'
        calls = []

        def fake_run(command, **kwargs):
            calls.append(command)
            return procs.subprocess.CompletedProcess(command, 0, output, b'')

        monkeypatch.setattr(procs.subprocess, 'run', fake_run)
        assert procs.child_pids('/proc', 4321, 'darwin') == [5001, 5002]
        assert calls and calls[0][:2] == ['ps', '-A'], calls

    @pytest.mark.skipif(sys.platform != 'darwin', reason='needs the real ps from macOS')
    def test_the_real_ps_output_is_parsed_on_macos(self):
        """The parsing above is fake output; macOS CI runs the real ``ps -A -o pid=,ppid=``.

        ``ps`` is in the base system and its headerless two-column output is stable, but a fake
        fixture cannot catch a column order or a locale change on the machine that will actually
        reap a browser. This spawns one child and asks the real command for the tree.
        """
        child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        try:
            assert child.pid in procs.child_pids('/proc', os.getpid(), 'darwin')
        finally:
            child.terminate()
            child.wait(timeout=10)

    def test_macos_reaps_the_browsers_before_the_driver(self, monkeypatch):
        output = b'4321 1\n5001 4321\n'
        monkeypatch.setattr(
            procs.subprocess, 'run', lambda command, **kw: procs.subprocess.CompletedProcess(command, 0, output, b'')
        )
        killed = []
        monkeypatch.setattr(procs.os, 'kill', lambda pid, _signal: killed.append(pid))
        stopped, reason = procs.reap_process(4321, 'darwin')
        assert (stopped, reason) == (True, '')
        assert killed == [5001, 4321], killed

    def test_a_ps_that_cannot_be_read_kills_the_driver_and_says_so(self, monkeypatch):
        """An unreadable ``ps`` must not claim a tree kill it did not do."""
        monkeypatch.setattr(
            procs.subprocess, 'run', lambda command, **kw: procs.subprocess.CompletedProcess(command, 1, b'', b'nope')
        )
        killed = []
        monkeypatch.setattr(procs.os, 'kill', lambda pid, _signal: killed.append(pid))
        stopped, _reason = procs.reap_process(4321, 'darwin')
        assert stopped is True
        assert killed == [4321], 'the driver alone is what was actually killed'

    def test_a_process_the_kernel_does_not_know_is_already_stopped(self, monkeypatch):
        def raise_lookup(_pid, _signal):
            raise ProcessLookupError

        monkeypatch.setattr(procs.os, 'kill', raise_lookup)
        assert procs.reap_process(4321, 'linux', '/definitely/nowhere') == (True, '')

    def test_a_refused_kill_is_reported_not_swallowed(self, monkeypatch):
        def refuse(_pid, _signal):
            raise PermissionError('Operation not permitted')

        monkeypatch.setattr(procs.os, 'kill', refuse)
        stopped, reason = procs.reap_process(4321, 'linux', '/definitely/nowhere')
        assert stopped is False
        assert 'permitted' in reason and '4321' in reason

    def test_the_close_path_marks_the_session_dead_even_when_the_reap_refused(self):
        # The promise is about the worker's session, not about the process: leaving a live driver in place
        # is what made the next crawl of that platform wait out the profile lock.
        block = (
            _backend_source('services/ingest/lifecycle.py').split('def close_login_browser', 1)[1].split('\ndef ', 1)[0]
        )
        assert 'procs.reap_process(' in block
        assert 'crawler.driver = DeadDriver()' in block
        assert 'suppress(Exception):\n            subprocess.run' not in block


class TestAModeThatNeedsWindowsIsRefusedBeforeItCostsARun:
    def test_every_requirement_token_has_words_in_both_languages(self):
        for token in REQUIREMENTS:
            key = requirements.REQUIREMENT_LABELS[token]
            for lang, table in MESSAGES.items():
                assert table.get(key) and table[key] != key, (token, lang)

    def test_the_front_end_holds_the_same_token_list_as_the_server(self):
        # A computed key is only safe when the WHOLE universe of values was asked about (the nodeType
        # lesson): a token the server can send with no word in the browser dictionary prints an empty
        # reason. The dictionary is app.js's remainder plus every js/i18n/<domain>.js.
        root = BACKEND / 'static' / 'js'
        words = catalog_keys()
        # The token → word table moved with the capability matrix (Stage 8): it is read there.
        table = (root / 'capabilities.js').read_text(encoding='utf-8')
        listed = set(re.findall(r"(\w+):\s*'cap\.requires[A-Za-z]+'", table))
        assert listed == set(REQUIREMENTS), listed
        missing = [
            f'{requirements.REQUIREMENT_LABELS[token]} in {lang}'
            for token in REQUIREMENTS
            for lang in ('en', 'zh')
            if requirements.REQUIREMENT_LABELS[token] not in words[lang]
        ]
        assert missing == [], f'requirement tokens with no word: {missing}'

    def test_the_harvest_mode_carries_the_requirement_and_the_boards_do_not(self):
        hongguo = next(capability for capability in capabilities.CAPABILITIES if capability.platform == 'hongguo')
        by_key = {mode.key: mode for mode in hongguo.modes}
        assert by_key['comments'].requires == 'windows_desktop'
        assert [key for key, mode in by_key.items() if not mode.requires], 'the boards run anywhere'

    def test_a_windows_desktop_runs_it_and_everything_else_refuses(self):
        mode = _harvest_mode()
        assert mode_blocker(mode, 'win32', cloud=False) == ''
        for system, cloud in (('linux', False), ('darwin', False), ('win32', True)):
            blocked = mode_blocker(mode, system, cloud)
            assert blocked, (system, cloud)
            assert 'Windows' in MESSAGES['en'][blocked]

    def test_the_machine_answer_agrees_with_the_per_mode_verdict(self):
        assert machine_requirements('linux', cloud=False)['windows_desktop'] is False
        assert requirement_met('windows_desktop', 'win32', cloud=True) is False
        assert requirement_met('an_unknown_token', 'linux', cloud=True) is True, 'never hide on a guess'

    def test_the_capabilities_payload_carries_the_requirement(self):
        harvest = [
            capabilities._mode_as_dict(mode)
            for capability in capabilities.CAPABILITIES
            for mode in capability.modes
            if mode.requires
        ]
        assert harvest and harvest[0]['requires'] == 'windows_desktop'
        assert all('requires' in m for m in capabilities.as_dict()['platforms'][0]['modes'])

    def test_the_backend_validation_refuses_the_mode_on_a_linux_server(self, monkeypatch):
        monkeypatch.setattr(machine, 'platform_name', lambda system=None: 'linux')
        canvas = {
            'nodes': [
                {
                    'id': 'node-1',
                    'type': 'source',
                    'platform': 'hongguo',
                    'params': {'collect': 'comments', 'urls': 'https://hongguoduanju.com/detail?series_id=1'},
                },
                {'id': 'node-2', 'type': 'output', 'params': {}},
            ],
            'connections': [{'from': 'node-1', 'to': 'node-2'}],
        }
        messages = WorkflowEngine(canvas).validate()
        about_node = [message for message in messages if 'node-1' in message]
        assert len(about_node) == 1, about_node
        assert 'Windows' in about_node[0] or '这台机器' in about_node[0], about_node

    def test_the_same_canvas_on_a_windows_box_is_not_refused_for_the_machine(self, monkeypatch):
        monkeypatch.setattr(machine, 'platform_name', lambda system=None: 'win32')
        canvas = {
            'nodes': [
                {
                    'id': 'node-1',
                    'type': 'source',
                    'platform': 'hongguo',
                    'params': {'collect': 'comments', 'urls': 'https://hongguoduanju.com/detail?series_id=1'},
                },
                {'id': 'node-2', 'type': 'output', 'params': {}},
            ],
            'connections': [{'from': 'node-1', 'to': 'node-2'}],
        }
        assert not [m for m in WorkflowEngine(canvas).validate() if 'Windows' in m or '这台机器' in m]


def _harvest_mode():
    for capability in capabilities.CAPABILITIES:
        for mode in capability.modes:
            if mode.requires == 'windows_desktop':
                return mode
    raise AssertionError('no mode carries the windows_desktop requirement')


class TestAConsoleThatCannotWriteChineseIsFixedAtStartup:
    @staticmethod
    def _pair(encoding: str):
        buffer = io.BytesIO()
        # ``newline='\n'`` because the thing under test is the ENCODING: left at its default a Windows host
        # turns every ``\n`` into ``\r\n`` and the assertion ends up describing the box it ran on.
        return buffer, io.TextIOWrapper(buffer, encoding=encoding, newline='\n')

    def test_a_stream_that_holds_han_characters_keeps_its_encoding(self):
        buffer, stream = self._pair('utf-8')
        assert machine.can_write_chinese(stream) is True
        assert machine.pin_console(stream) == ''
        stream.write('汉字 ok\n')
        stream.flush()
        assert '汉字' in buffer.getvalue().decode('utf-8')

    def test_an_ascii_console_is_moved_to_utf8_and_says_what_it_was(self):
        buffer, stream = self._pair('ascii')
        assert machine.can_write_chinese(stream) is False
        assert machine.pin_console(stream) == 'ascii'
        stream.write('汉字\n')
        stream.flush()
        assert buffer.getvalue().decode('utf-8') == '汉字\n'

    def test_an_unmappable_character_never_costs_the_whole_line(self):
        buffer, stream = self._pair('cp437')
        machine.pin_console(stream)
        stream.write('问题 \ud800\n')  # a lone surrogate: nothing in the tree can encode it
        stream.flush()
        written = buffer.getvalue().decode('utf-8', 'replace')
        assert '问题' in written, 'the rest of the line still reached the console'

    def test_a_stream_naming_an_unknown_codec_is_not_credited_with_writing_han(self):
        # ``TextIOWrapper`` refuses a bad codec at construction, so the only way this branch is reached is
        # a foreign stream object that REPORTS a name no codec answers to — a tee, a captured pipe, a
        # test double. Those are exactly the objects that decide whether the app's console line survives.
        class Foreign:
            encoding = 'not-a-codec'

        assert machine.can_write_chinese(Foreign()) is False

    def test_a_stream_without_reconfigure_is_left_alone(self):
        class Plain:
            encoding = 'ascii'

            def write(self, _text):
                raise UnicodeEncodeError('ascii', 'x', 0, 1, 'nope')

        assert machine.pin_console(Plain(), 'stdout') == ''

    def test_the_pinning_runs_at_import_not_per_request(self):
        source = _backend_source('app.py')
        block = source.split('def pin_console_streams', 1)[1].split('\ndef ', 1)[0]
        assert 'machine.pin_console(' in block
        assert 'pin_console_streams()' in source.split('def pin_console_streams', 1)[1]
