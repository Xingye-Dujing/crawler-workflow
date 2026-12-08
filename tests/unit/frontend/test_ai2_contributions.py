"""Client-panel contributions: the runtime tables, and the shell reading them.

A `panel-pack` may ship a browser half that adds commands, artifact previews and tool cards. The
tables that hold them are owner-scoped (unloading takes exactly its rows back) and the shell
consumes them from one place each: the palette, `host.applyArtifact` and the toolkit.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from node_runner import run_node

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / 'ai_ui' / 'src'
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_ai2_contributions.mjs'
PALETTE = ROOT / 'tests' / 'frontend' / 'harness_ai2_palette.mjs'


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
def test_the_contribution_tables_are_owner_scoped():
    proc = run_node(str(HARNESS))
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-1200:]
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert result['checks'] >= 26


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
def test_a_contribution_reaches_the_command_palette():
    """The real palette component, server-rendered: a loaded panel's command is a row, a disposed
    one is gone, and the shell's own id keeps the shell's label."""
    proc = run_node(str(PALETTE))
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-1200:]
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert result['checks'] >= 6


def test_the_palette_toolkit_and_previews_read_the_tables():
    palette = (SRC / 'CommandPalette.tsx').read_text(encoding='utf-8')
    assert 'registeredCommands()' in palette and 'useContributions()' in palette
    app = (SRC / 'App.tsx').read_text(encoding='utf-8')
    assert 'mergeToolUIs' in app and 'buildToolkit()' in app
    host = (SRC / 'host.ts').read_text(encoding='utf-8')
    assert 'previewFor(kind)' in host
    assert host.index("kind === 'plugin_manifest'") < host.index('previewFor(kind)'), (
        'a contributed preview must not shadow a product kind'
    )


def test_a_client_panel_registers_only_while_mounted():
    outlet = (SRC / 'shell' / 'PanelOutlet.tsx').read_text(encoding='utf-8')
    assert 'registerClientModule(entry.id' in outlet
    assert 'dispose()' in outlet, 'unmounting must take the contributions back'
    assert 'entry.withheld' in outlet, 'a withheld panel must not contribute'
    assert 'if (!visible || entry.withheld || renderer' in outlet, (
        'the REGISTRATION effect must skip a withheld or hidden panel'
    )
    contributions = (SRC / 'shell' / 'contributions.ts').read_text(encoding='utf-8')
    for table in ('commands', 'previews', 'toolUIs'):
        assert f'{table}:' in contributions
    assert 'already owned by' in contributions, 'a duplicate is refused by name, never replaced'
