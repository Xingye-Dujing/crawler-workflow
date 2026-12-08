"""The island's panel list is the boot map, and every declared renderer is a directory entry.

Two facts are pinned here because a human will otherwise re-add a second list: the renderer id a
manifest declares must exist as `panels/<id>/index.tsx`, and the shell — not `App.tsx` — is where
the rail and the outlet read `boot.entries`.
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
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_ai2_boot.mjs'


def test_every_island_panel_has_a_renderer_directory():
    from capabilities_kernel import panel

    wanted = {
        manifest.placement('island').renderer
        for manifest in panel.manifests()
        if manifest.placement('island') is not None
    }
    directories = {path.parent.name for path in (SRC / 'panels').glob('*/index.tsx')}
    assert directories == wanted


def test_the_shell_is_the_only_panel_list():
    shell = (SRC / 'shell' / 'PanelShell.tsx').read_text(encoding='utf-8')
    assert 'boot.entries' in shell and '<PanelRail' in shell and '<PanelOutlet' in shell
    app = (SRC / 'App.tsx').read_text(encoding='utf-8')
    for dead in ('sessionsOpen', 'settingsOpen', 'monitorsOpen', 'studioOpen', '<Studio'):
        assert dead not in app, f'App.tsx still carries the old panel switch: {dead}'
    assert not (SRC / 'Studio.tsx').exists(), 'the studio modal is replaced by panels'


def test_the_registry_globs_the_panel_directories():
    registry = (SRC / 'shell' / 'registry.ts').read_text(encoding='utf-8')
    assert "import.meta.glob('../panels/*/index.tsx')" in registry
    assert 'panelLoader' in registry


def test_every_island_dropdown_is_the_omm_control():
    """One design language: the island renders the OMM-ZEN `.cselect` markup, not a native select."""
    owner = (SRC / 'components' / 'OmmSelect.tsx').read_text(encoding='utf-8')
    assert 'cselect-trigger' in owner and 'cselect-menu' in owner, 'the OMM-ZEN classes are the contract'
    assert 'createPortal' in owner, 'the popup leaves a scrolling panel without leaving the body'
    for name in (
        'Settings.tsx',
        'Monitors.tsx',
        'panels/chat/index.tsx',
        'panels/git/index.tsx',
        'panels/knowledge/index.tsx',
        'panels/studio/sections.tsx',
    ):
        source = (SRC / name).read_text(encoding='utf-8')
        assert '<select' not in source, f'{name} still renders a native select'
        assert 'OmmSelect' in source, f'{name} does not use the OMM-ZEN control'
    classic = (ROOT / 'backend' / 'static' / 'js' / 'custom-select.js').read_text(encoding='utf-8')
    assert '.cixi-ai-root, #ai-root' in classic, 'the classic enhancer must not wrap a React-owned select'


def test_a_pack_change_reaches_the_open_island():
    """Installing, disabling or removing a pack changes the map; neither host may need a reload."""
    shell = (SRC / 'shell' / 'PanelShell.tsx').read_text(encoding='utf-8')
    assert '/api/panels/events' in shell and 'EventSource' in shell and 'refresh()' in shell
    sections = (SRC / 'panels' / 'studio' / 'sections.tsx').read_text(encoding='utf-8')
    assert 'usePanelStore.getState().refresh()' in sections, 'a plugin mutation must refetch the map'
    store = (SRC / 'shell' / 'store.ts').read_text(encoding='utf-8')
    assert 'refresh: async' in store and 'item.id === current && item.enabled' in store, (
        'a refresh keeps the panel the reader is looking at'
    )


def test_a_file_the_viewer_cannot_render_says_so():
    """`kind='file'` has no reader in the viewer; it used to render the loading line forever even
    though the metadata already knew `viewable: false`."""
    viewer = (SRC / 'panels' / 'viewer' / 'index.tsx').read_text(encoding='utf-8')
    assert 'meta.viewable' in viewer and 'panel.viewer.unsupported' in viewer
    assert "meta.kind === 'file'" in viewer


def test_irreversible_panel_deletes_use_the_one_dialog_shell():
    """Archived chats, user skills, memories, plugins and Python scripts are destroyed on one
    click; each now asks through the page's dialog before the request."""
    archived = (SRC / 'ArchivedSessions.tsx').read_text(encoding='utf-8')
    assert 'confirmAction' in archived and 'ai.confirmDeleteConversation' in archived
    studio = (SRC / 'panels' / 'studio' / 'sections.tsx').read_text(encoding='utf-8')
    for key in (
        'ai.confirmDeleteSkill',
        'ai.confirmDeleteMemory',
        'ai.confirmUninstallPlugin',
        'ai.confirmDeleteScript',
    ):
        assert key in studio, f'{key} is missing from the destructive panel actions'
    catalogue = (ROOT / 'backend' / 'static' / 'js' / 'i18n' / 'ai.js').read_text(encoding='utf-8')
    for key in (
        'ai.confirmDeleteSkill',
        'ai.confirmDeleteMemory',
        'ai.confirmUninstallPlugin',
        'ai.confirmDeleteScript',
    ):
        assert catalogue.count(f"'{key}'") == 2, f'{key} needs both languages'


def test_switching_panels_keeps_an_unsaved_draft():
    """A panel is a surface, not a modal: leaving the knowledge or studio editor and coming back
    must show the draft the reader left. The shell holds every visited panel mounted and hides the
    rest (the chat's own rule), so state survives without replaying a stored draft into a
    different entry; only the visible surface registers client contributions."""
    shell = (SRC / 'shell' / 'PanelShell.tsx').read_text(encoding='utf-8')
    assert 'visited' in shell and 'heldPanels' in shell
    assert 'hidden={!shown}' in shell and 'visible={shown}' in shell
    assert 'key={active}' not in shell, 'keying the outlet by the active id remounts on every switch'
    assert 'sessionStorage' not in shell and 'localStorage' not in shell, 'a draft is state, not a replay'
    outlet = (SRC / 'shell' / 'PanelOutlet.tsx').read_text(encoding='utf-8')
    assert 'visible = true' in outlet
    assert 'if (!visible || entry.withheld' in outlet
    assert 'renderer, visible]' in outlet, 'a hidden panel must not keep its commands registered'
    store = (SRC / 'shell' / 'store.ts').read_text(encoding='utf-8')
    assert 'panelParams' in store
    assert 'params ?? current.panelParams[id]' in store, 'a rail click keeps the payload the panel holds'
    knowledge = (SRC / 'panels' / 'knowledge' / 'index.tsx').read_text(encoding='utf-8')
    assert "hidden={tab !== 'memory'}" in knowledge and "hidden={tab !== 'base'}" in knowledge, (
        'a memory draft must survive a look at the base tab'
    )


def test_a_corrupt_layout_is_named_on_screen():
    """A layout the server could not read resets the rail; the map carries the reason and the
    shell must show it instead of silently drawing the defaults."""
    shell = (SRC / 'shell' / 'PanelShell.tsx').read_text(encoding='utf-8')
    assert 'boot.layout_error' in shell
    assert "t('panel.layout'" in shell, 'the reason is the translated sentence, not a raw field'


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
def test_the_boot_parser_refuses_a_malformed_map_by_name():
    proc = run_node(str(HARNESS))
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-1200:]
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert result['checks'] >= 6
