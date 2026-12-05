"""The panel's corners obey the product's one radius token, and no surface is painted pure black."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / 'ai_ui' / 'src'


def test_every_arbitrary_radius_is_token_based():
    offenders = []
    for path in SRC.rglob('*.tsx'):
        text = path.read_text(encoding='utf-8')
        for match in re.finditer(r'rounded-\[([^\]]+)\]', text):
            value = match.group(1)
            if 'var(--' not in value and not value.startswith('inherit'):
                offenders.append(f'{path.relative_to(ROOT)}: rounded-[{value}]')
    assert offenders == [], 'use a --radius-mapped class, not a literal corner: ' + '; '.join(offenders)


def test_no_surface_is_painted_black():
    offenders = []
    for path in SRC.rglob('*.tsx'):
        text = path.read_text(encoding='utf-8')
        if 'bg-black' in text or re.search(r'\bbg-foreground(?![/-])', text):
            offenders.append(str(path.relative_to(ROOT)))
    assert offenders == [], 'the product ground is --paper, never black: ' + ', '.join(offenders)


def test_the_radius_scale_is_one_token():
    css = (SRC / 'styles.css').read_text(encoding='utf-8')
    for name in ('--radius-sm', '--radius-md', '--radius-lg', '--radius-xl', '--radius-2xl'):
        assert f'{name}: var(--radius)' in css
