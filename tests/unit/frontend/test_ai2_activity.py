"""The AI panel always says what the assistant is doing.

The harness bundles the REAL ``ai_ui/src/activity.ts`` with the esbuild vite already installs and
drives the mapping from blocks, drafts, pending cards and progress.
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
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_ai2_activity.mjs'


def test_the_running_activity_names_what_the_ai_is_doing():
    proc = run_node(str(HARNESS))
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-1200:]
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert result['checks'] >= 20
