"""Every catalogue key the /ai2 sources name exists in the browser files the preview loads.

The island resolves `t('ai.x')` against `I18N_CATALOGUES`; `main.tsx` names the five domains that
fill it, so the test reads that list instead of keeping a second one. A composed key
(`ai.cap.${x}`) is a prefix, not an entry: it ends in a dot and is skipped, and its tail is checked
by its owner.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / 'ai_ui' / 'src'
I18N = ROOT / 'backend' / 'static' / 'js' / 'i18n'

KEY = re.compile(r"'((?:ai|dialog|panel)\.[A-Za-z0-9_.]+)'")


def _catalogues() -> list[Path]:
    main = (SRC / 'main.tsx').read_text(encoding='utf-8')
    # The files are mounted under the page's own base (`/crawler/js/...` behind the proxy), so the
    # names live in one array and the prefix is computed at runtime.
    match = re.search(r'const files = \[([^\]]+)\]', main)
    assert match, 'main.tsx names the catalogue domains it loads'
    names = re.findall(r"'([A-Za-z0-9_]+)'", match.group(1))
    assert len(names) == 5, f'the preview loads its five domains: {names}'
    return [I18N / f'{name}.js' for name in names]


def test_every_named_key_is_in_the_browser_catalogue():
    declared = set()
    for path in _catalogues():
        declared.update(re.findall(r"'([A-Za-z0-9_.]+)':", path.read_text(encoding='utf-8')))
    used = set()
    for path in SRC.rglob('*.ts*'):
        used.update(KEY.findall(path.read_text(encoding='utf-8')))
    missing = sorted(key for key in used if not key.endswith('.') and key not in declared)
    assert missing == [], 'the /ai2 sources name keys the browser catalogue does not hold: ' + ', '.join(missing)


def test_the_ai_catalogue_carries_both_languages_of_every_key_it_declares():
    text = (I18N / 'ai.js').read_text(encoding='utf-8')
    keys = re.findall(r"'([A-Za-z0-9_.]+)':", text)
    duplicated = sorted({key for key in keys if keys.count(key) < 2})
    assert duplicated == [], 'a key declared in one language only: ' + ', '.join(duplicated)
