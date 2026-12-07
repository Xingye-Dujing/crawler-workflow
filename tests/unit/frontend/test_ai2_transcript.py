"""One question is ONE card, and its answer survives a reload.

The harness bundles the REAL ``ai_ui/src/model.ts`` transcript folding with the esbuild vite
already installs and drives it through a live turn and two stored turns.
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
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_ai2_transcript.mjs'


def test_a_question_is_one_card_and_its_answer_survives_a_reload():
    proc = run_node(str(HARNESS))
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-1200:]
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert result['checks'] >= 16
