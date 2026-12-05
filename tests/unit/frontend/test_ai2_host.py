"""The artifact card applies through the page's own writers, never a second canvas/chart path.

The harness bundles the REAL ``ai_ui/src/host.ts`` with the esbuild vite already installs and drives
it against a fake page. What it proves is the contract the island depends on: a workflow goes through
the page's ``loadFromJSON``/``execute``, a chart is painted by the page's viewer only after the server
validated the spec, a dirty canvas asks first, and a kind with no writer refuses by name rather than
doing nothing.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from node_runner import run_node

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(shutil.which('node') is None, reason='node not installed'),
]

ROOT = Path(__file__).resolve().parents[3]
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_ai2_host.mjs'


def test_the_island_applies_artifacts_through_the_host_page():
    proc = run_node(str(HARNESS))
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-1200:]
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert result['checks'] >= 16


def test_the_classic_page_lends_the_island_its_writers():
    """`workflow`/`canvas` are top-level `const`s in classic scripts: lexical bindings, not window
    properties. The page therefore publishes one getter bridge, and the island reads it; a missing
    getter would make applying a workflow refuse on the product page."""
    source = (ROOT / 'backend' / 'static' / 'js' / 'ai-bridge.js').read_text(encoding='utf-8')
    assert 'window.__cixiHost = {' in source
    for name in ('workflow', 'canvas', 'LayoutStrategy', 'showDialog', 'renderChartPreview'):
        assert f'get {name}()' in source, f'the host bridge does not lend {name}'
    host = (ROOT / 'ai_ui' / 'src' / 'host.ts').read_text(encoding='utf-8')
    assert '__cixiHost' in host
    page = (ROOT / 'backend' / 'static' / 'index.html').read_text(encoding='utf-8')
    assert 'js/ai-bridge.js' in page, 'the product page must load the bridge before the island'
