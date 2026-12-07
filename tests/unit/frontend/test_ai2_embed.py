"""`window.CixiAiPanel` is the only door the page uses, and it carries commands.

The harness bundles the REAL `embed.ts` + `commands.ts` (one copy, via the esbuild vite ships) and
drives every entry point. What it proves: the page can reach the handle, each entry point becomes its
own command, a retired handler is not called, and a command sent before the island mounted is handed
to the next registration (bounded, never replayed forever).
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
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_ai2_facade.mjs'


def test_the_panel_facade_maps_entry_points_to_commands():
    proc = run_node(str(HARNESS))
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-1200:]
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert result['checks'] >= 12
