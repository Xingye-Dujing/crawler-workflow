"""The island's dock chrome shares the classic panel's browser slots and its dock-only controls.

The behaviour itself is measured in Chrome (`/ai2?chrome=dock`: 520px, ArrowLeft widens and persists,
full toggles, Escape returns, close shows the launcher). What a unit test can pin cheaply is the
contract that makes the future `index.html` switch keep a reader's size: the same
`crawler_ai_workspace` fields and one mode switch that gates pin/full/close.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / 'ai_ui' / 'src'


def test_the_dock_chrome_reads_the_classic_panel_slots():
    prefs = (SRC / 'prefs.ts').read_text(encoding='utf-8')
    for field in ('width: number', 'full: boolean', 'pinned: boolean'):
        assert field in prefs, f'the shared browser prefs lost {field}'
    dock = (SRC / 'DockFrame.tsx').read_text(encoding='utf-8')
    assert 'savePrefs({ width' in dock, 'a dragged width must survive a reload'
    assert 'ArrowLeft' in dock and 'ArrowRight' in dock, 'the separator is keyboard-resizable'


def test_dock_controls_exist_only_in_dock_mode():
    shell = (SRC / 'shell' / 'PanelShell.tsx').read_text(encoding='utf-8')
    assert "shell.mode === 'dock'" in shell
    for key in ('ai.pinOn', 'ai.pinOff', 'ai.fullscreen', 'ai.close'):
        assert key in shell, f'the dock header does not offer {key}'
    main = (SRC / 'main.tsx').read_text(encoding='utf-8')
    assert "get('chrome') === 'dock'" in main, 'the preview must be able to render the real dock'


def test_the_classic_select_popup_is_not_a_dismissal():
    """The page upgrades the panel's provider <select> into `.cselect` and renders the option menu
    into <body>. Its press is outside the dock element, so the dock's outside-click guard closed
    the workspace before an option could be chosen."""
    dock = (SRC / 'DockFrame.tsx').read_text(encoding='utf-8')
    assert '.cselect, .cselect-menu, .cselect-trigger' in dock, 'the picker popup is read as a dismissal'
    assert "querySelector('.cselect-menu.open')" in dock, 'an open picker must own the next outside press'


def test_a_closed_dock_keeps_the_session_alive_and_escape_belongs_to_the_top_layer():
    """Closing the island used to unmount it: the draft, the queue and the reattached stream went
    with it. It now stays mounted and hidden. Escape closes one layer, so an open dialog or the
    command palette must not also drop the dock out of full screen."""
    dock = (SRC / 'DockFrame.tsx').read_text(encoding='utf-8')
    assert 'setMounted' in dock and "display: 'none'" in dock
    assert 'standalone && !open' in dock, 'the standalone preview keeps its launcher'
    assert 'if (event.defaultPrevented) return' in dock
    assert "event.key !== 'Escape' || !full || !open" in dock
    assert '[data-slot="ai-command-palette"]' in dock and '[data-slot="dialog-content"]' in dock


def test_a_closed_dock_does_not_arm_an_invisible_palette_or_keep_polling():
    """The closed dock stays mounted; its React tree used to toggle a palette inside display:none
    and keep its polls alive. The shell now says whether it is visible, and Ctrl+K reveals it."""
    dock = (SRC / 'DockFrame.tsx').read_text(encoding='utf-8')
    assert 'visible: open' in dock and 'visible: boolean' in dock
    app = (SRC / 'App.tsx').read_text(encoding='utf-8')
    assert 'if (!shell.visible)' in app and 'shell.show()' in app
    assert 'setPaletteOpen(false)' in app
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    assert 'if (!shell.visible) return undefined' in session
    recipes = (SRC / 'Recipes.tsx').read_text(encoding='utf-8')
    assert 'if (!visible) return undefined' in recipes
    monitors = (SRC / 'Monitors.tsx').read_text(encoding='utf-8')
    assert 'if (!visible) return' in monitors


def test_a_drag_start_is_not_an_outside_click_and_ctrl_k_waits_for_the_first_mount():
    """A pointerdown on a draggable row starts a drag, not a dismissal; and the palette shortcut must
    work before the island (and App's own listener) has ever mounted."""
    dock = (SRC / 'DockFrame.tsx').read_text(encoding='utf-8')
    assert '[draggable="true"]' in dock, 'a dataset drag lost its drop target when the dock closed'
    assert 'requestPalette' in dock and "event.key.toLowerCase() !== 'k'" in dock
    commands = (SRC / 'commands.ts').read_text(encoding='utf-8')
    assert 'takePaletteRequest' in commands
    app = (SRC / 'App.tsx').read_text(encoding='utf-8')
    assert 'takePaletteRequest()' in app, 'the held Ctrl+K must open the palette on mount'
    bridge = (ROOT / 'backend' / 'static' / 'js' / 'ai-bridge.js').read_text(encoding='utf-8')
    assert '__cixiAiPending' in bridge, 'an entry point before the module must not be dropped'


def test_archived_conversations_have_a_management_surface():
    """Archiving takes a chat out of the sidebar; without a panel of its own it could never be
    seen, restored or deleted again."""
    panel = (SRC / 'ArchivedSessions.tsx').read_text(encoding='utf-8')
    assert '/conversations?archived=1' in panel, 'the panel lists only archived conversations'
    assert 'JSON.stringify({ archived: false })' in panel, 'restoring un-archives the row'
    assert 'del(`/conversations/${encodeURIComponent(id)}`)' in panel, 'an archived chat can be deleted'
    app = (SRC / 'panels' / 'sessions' / 'index.tsx').read_text(encoding='utf-8')
    assert '<ArchivedSessions />' in app, 'the sidebar offers the archived panel'


def test_artifact_actions_keep_one_line_and_reasoning_is_compact():
    """A squeezed dock wrapped every action label onto two lines ("复制" / "JSON"), and the muted
    reasoning panel turned a small label into a section of the answer."""
    ui = (SRC / 'ToolUIs.tsx').read_text(encoding='utf-8')
    assert '[&>button]:shrink-0 [&>button]:whitespace-nowrap' in ui, 'an action label must stay on one line'
    assert 'className="aui-enter-soft my-2 flex w-full max-w-sm flex-col gap-2"' in ui, (
        'the artifact keeps outer spacing'
    )
    thread = (SRC / 'components' / 'assistant-ui' / 'elements' / 'thread.aui.tsx').read_text(encoding='utf-8')
    assert 'variant="ghost"' in thread, 'reasoning is a chip, not a full-width panel'
    assert 'text-[11px] leading-none hover:bg-muted/70 [&_svg]:size-3.5' in thread, 'the chip is small'
