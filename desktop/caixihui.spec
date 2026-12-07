# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller onedir spec for the Windows desktop build.

The build is deliberately a FOLDER, not a one-file exe: one-file unpacks every library
to %TEMP% on each launch, starts slowly, and is the shape antivirus heuristics dislike.
The folder is compressed once into a zip by ``build_windows.ps1`` for distribution.

Size is controlled by building in ``.venv-build`` (runtime requirements only, no torch /
transformers / pyarrow / mitmproxy) and by excluding optional stacks here. See
``requirements-runtime.txt`` and ``README.md``.
"""

import glob
import os
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

SPEC_DIR = Path(SPECPATH).resolve()
ROOT = SPEC_DIR.parent
BACKEND = ROOT / 'backend'
if str(SPEC_DIR) not in sys.path:
    sys.path.insert(0, str(SPEC_DIR))
from frozen_modules import capability_manifest_datas, package_module_names, source_snapshot_datas
# UPX is NOT applied here: PyInstaller compresses nothing and barely says so when the tool is
# not on PATH, which would make the shipped folder's size a guess. `build_windows.ps1` runs
# `compress_dist.py` after the prune step — it names the missing tool, verifies each file with
# `upx -t` and restores anything it cannot prove. See desktop/compress_dist.py.

datas = [
    # Flask serves index.html/JS/CSS itself; world.json is read directly by biblio_geo.
    (str(BACKEND / 'static'), 'static'),
    (str(BACKEND / 'services' / 'components' / 'default_catalog.json'), 'services/components'),
    (str(ROOT / 'samples'), 'samples'),
    (str(ROOT / 'README.md'), '.'),
    # First-run assets the launcher copies into the user's data root (never overwritten).
    (str(ROOT / 'data' / 'workflows' / '红果短剧-四个热播榜.json'), 'seed/workflows'),
]
# A read-only source snapshot so the packaged AI can cite a file and a line (the developer skill).
datas += source_snapshot_datas(BACKEND, ROOT)
# The capability registry learns ids by LISTING ``capabilities_kernel/<kind>/<id>/manifest.py``; the
# compiled modules alone give it nothing to list. Without these files the packaged app dies at import
# with ``LookupError: no operator manifest 'filter_rows'`` (measured 2026-12-01).
datas += capability_manifest_datas(BACKEND)
for model in sorted(glob.glob(str(ROOT / 'data' / 'models' / '*.pkl'))):
    datas.append((model, 'seed/models'))

# jieba's dictionary and snownlp's small model files are package DATA, not Python imports;
# PyInstaller's generic hooks do not always see them.
datas += collect_data_files('jieba')
datas += collect_data_files('snownlp')

binaries = []
# Selenium Manager is the automatic driver resolver. PyInstaller's selenium hook normally
# carries it, but the path is cheap to state explicitly and its absence is a first-crawl
# failure that only appears on a clean machine.
try:
    import selenium

    manager = Path(selenium.__file__).parent / 'webdriver' / 'common' / 'windows' / 'selenium-manager.exe'
    if manager.is_file():
        binaries.append((str(manager), 'selenium/webdriver/common/windows'))
except Exception:
    pass

# A portable chromedriver can be dropped into drivers/ before building. We never download
# one at build time because the correct version is the one matching the USER's Chrome.
for driver in glob.glob(str(ROOT / 'drivers' / 'chromedriver.exe')):
    binaries.append((driver, 'drivers'))

# onnxruntime is the runtime the packaged app answers bert nodes with, and it loads its C++
# backend as a DLL beside its own .pyd. Stated explicitly because a missing piece there is not a
# boot failure - the import is lazy - it is a refusal on the first bert run on the user's machine.
try:
    binaries += collect_dynamic_libs('onnxruntime')
except Exception:
    pass

# The native window host (Edge WebView2). pywebview's own hook collects webview/lib and the
# clr_loader DLLs; pythonnet 3.x additionally loads Python.Runtime.dll from ``pythonnet/runtime``
# (not from the bundle root the upstream hook copies it to), so the file is placed where the
# package looks for it or the window cannot start at all.
try:
    import pythonnet

    runtime = Path(pythonnet.__file__).parent / 'runtime'
    for runtime_file in sorted(runtime.glob('*')):
        datas.append((str(runtime_file), 'pythonnet/runtime'))
except Exception:
    pass

hiddenimports = []
# Every top-level backend package is named here, not left to static analysis: ``nodes/registry.py``
# loads its plugins with ``importlib.import_module('nodes.executors')`` — a string the import graph
# cannot follow. This is not a hypothetical: a measured build (2026-10-29) shipped zero node plugins
# and died on the user's machine with ``ModuleNotFoundError: No module named 'nodes.executors'``,
# because the loop below called ``collect_submodules`` — which (a) needs the package on the SPEC's
# own sys.path (``pathex`` is only handed to Analysis, several lines later) and returns an empty list
# in silence when it is not, and (b) imports the package to read its ``__path__``, which this app must
# not do at build time (``runtime.state``/``stores`` build their singletons at import). Listing the
# tree imports nothing: see desktop/frozen_modules.py.
# ``tests/unit/desktop/test_desktop_packaging.py`` fails if a package appears under backend/ without
# being added here, if one named here has stopped existing, and if a file in a named package is not
# in the collected set.
for package in ('api', 'ai', 'ai_host', 'extensions', 'crawlers', 'services', 'analyzers', 'core', 'capabilities', 'capabilities_kernel', 'engine', 'nodes', 'panel_host', 'sessions', 'scheduling', 'i18n_catalog', 'runtime', 'surfaces'):
    hiddenimports += package_module_names(BACKEND, package)
# cryptography is imported inside verify_feed_signature (function-level, invisible to the
# analysis); without it a packaged build with a configured pubkey cannot verify a feed.
hiddenimports += [
    'core.config',
    'i18n',
    'runtime.state',
    'runtime.stores',
    'runtime.settings',
    'scheduling.clock',
    'sessions.profiles',
    'cryptography.hazmat.primitives.serialization',
    'cryptography.hazmat.primitives.asymmetric.ed25519',
    # Imported inside ``main()`` (the launcher keeps its boot path import-light), so state it
    # rather than trusting the analysis to reach a function-level import in the entry script.
    'bert_pack',
    # The native window is imported lazily inside ``native_window.run``; naming it here is what
    # makes PyInstaller follow it and run the pywebview/clr hooks that ship the WebView2 .NET parts.
    'webview',
    'webview.platforms.winforms',
    'webview.platforms.edgechromium',
    'clr',
    # The tray icon, imported lazily inside ``desktop/tray.py::DesktopShell.start``. pystray has no
    # PyInstaller hook of its own; without these two the packaged app starts with no tray and no
    # system notifications, and nothing says why.
    'pystray',
    'pystray._win32',
    # ``desktop/tray.py`` itself is imported inside ``start_desktop_shell`` (the launcher stays
    # import-light until the data root is settled), so the analysis needs the name stated.
    'tray',
]

# Optional/heavy stacks that are NOT part of the packaged runtime. The app already
# degrades without them and prints which method actually ran (see AGENTS.md).
excludes = [
    'torch',
    'torchvision',
    'torchaudio',
    'transformers',
    'sentence_transformers',
    'pyarrow',
    'mitmproxy',
    'mitmproxy_rs',
    'uiautomation',
    'tkinter',
    '_tkinter',
    'PyQt5',
    'PyQt6',
    'PySide2',
    'PySide6',
    'IPython',
    'jupyter',
    'notebook',
    'pytest',
    'pytest_cov',
    'pytest_socket',
    'pytest_timeout',
    'ruff',
    'pylint',
    'webdriver_manager',
    'tabulate',
    # Matplotlib GUI backends: the server only saves figures with Agg.
    'matplotlib.backends.backend_tkagg',
    'matplotlib.backends._tkagg',
    'matplotlib.backends.backend_qt5agg',
    'matplotlib.backends.backend_qtagg',
    'matplotlib.backends.backend_wx',
    'matplotlib.backends.backend_gtk3',
    'matplotlib.backends.backend_gtk3agg',
    'matplotlib.backends.backend_macosx',
    'matplotlib.backends.backend_nbagg',
    'matplotlib.backends.backend_webagg',
    'matplotlib.backends.backend_webagg_core',
    # Test modules are never needed at run time.
    'pandas.tests',
    'numpy.tests',
    'scipy.tests',
    'sklearn.tests',
    'matplotlib.tests',
]

a = Analysis(
    [str(SPEC_DIR / 'desktop_entry.py')],
    pathex=[str(BACKEND), str(SPEC_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)


def _version_resource() -> str:
    """Write a PE version resource naming THIS build, and return its path.

    ``version_info.txt`` used to be handed over verbatim, so every release of ``CaiXiHui.exe``
    reported file/product version 1.0.0.0 while ``version.json`` moved: Explorer's Details tab,
    crash dumps and endpoint inventories could not tell two builds apart. The number comes from
    the build script (``CIXI_APP_VERSION``) and falls back to the application's own
    ``APP_VERSION``; PyInstaller needs four numeric fields either way.
    """
    raw = (os.environ.get('CIXI_APP_VERSION') or '').strip()
    if not raw:
        source = (BACKEND / 'services' / 'version.py').read_text(encoding='utf-8')
        found = re.search(r"APP_VERSION\s*=\s*'([^']+)'", source)
        raw = found.group(1) if found else '0.0.0'
    fields = [int(part) for part in re.findall(r'\d+', raw)][:4]
    fields += [0] * (4 - len(fields))
    text = (SPEC_DIR / 'version_info.txt').read_text(encoding='utf-8')
    text = re.sub(r'filevers=\([^)]*\)', f'filevers={tuple(fields)}', text)
    text = re.sub(r'prodvers=\([^)]*\)', f'prodvers={tuple(fields)}', text)
    text = text.replace("'1.0.0.0'", f"'{'.'.join(str(field) for field in fields)}'")
    staged = ROOT / 'build' / 'pyinstaller'
    staged.mkdir(parents=True, exist_ok=True)
    target = staged / 'version_info.build.txt'
    target.write_text(text, encoding='utf-8')
    return str(target)


exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='CaiXiHui',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    # A desktop program, not a console: the page is shown in this process's own WebView2 window.
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(BACKEND / 'static' / 'icon.ico'),
    version=_version_resource(),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='CaiXiHui',
)
