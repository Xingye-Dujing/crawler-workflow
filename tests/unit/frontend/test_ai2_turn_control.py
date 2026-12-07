"""A turn can be steered, queued and stopped, and the panel says what happened.

The HTTP reader used to be the turn's driver, so switching conversations killed a long tool. The
backend now owns the driver; these checks pin the panel half: a decision tray above the composer,
a queue that waits for the current turn, a stop receipt and a real turn receipt.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / 'ai_ui' / 'src'
THREAD = SRC / 'components' / 'assistant-ui' / 'elements' / 'thread.aui.tsx'
SESSION = SRC / 'useAiSession.ts'
MODEL = SRC / 'model.ts'
SERVICE = ROOT / 'backend' / 'ai_host' / 'harness' / 'service.py'
WORKSPACE = ROOT / 'backend' / 'ai_host' / 'harness' / 'workspace.py'


def test_the_turn_is_driven_by_the_backend_not_the_reader():
    service = SERVICE.read_text(encoding='utf-8')
    workspace = WORKSPACE.read_text(encoding='utf-8')
    assert 'threading.Thread(target=drive' in service, 'the turn must run on its own thread'
    assert 'return self.subscribe(turn_id, after)' in service, 'the response is a reader'
    assert 'read_turn_events' in service, 'the durable event log is the one stream'
    assert 'service.subscribe(turn_id, after)' in workspace, 'a reattach uses the live service'
    assert '_refuse_while_running' in service, 'one conversation owns one live turn'


def test_a_second_send_while_running_is_a_queued_message():
    session = SESSION.read_text(encoding='utf-8')
    assert "post<{ ok?: boolean }>('/steer'" in session, 'mid-turn guidance uses the existing route'
    assert 'pending.length' in session and 'ai.answerPendingFirst' in session, 'a paused turn is answered first'
    assert 'queueHold' in session and 'row.conversation === activeId' in session, 'the queue is per conversation'
    thread = THREAD.read_text(encoding='utf-8')
    assert 'session.stop(false)' in thread, 'Mod+Enter stops and then sends the queued text'
    assert 'session.queueMessage(state.text)' in thread, 'Enter queues without a round trip'
    assert 'aui.composer.setText("")' in thread, 'a queued message leaves the composer'


def test_the_decision_tray_sits_above_the_composer_and_answers_by_key():
    thread = THREAD.read_text(encoding='utf-8')
    assert '<QueuedTurns />' in thread and '<PendingDecisionTray />' in thread
    assert thread.index('<PendingDecisionTray />') < thread.index('<Composer autoFocus')
    assert 'data-tray-option' in thread, 'options carry a number key'
    assert 'closest(' in thread and 'textarea' in thread, 'the tray never steals focus from a typist'
    assert 'data-decision-card' in (SRC / 'components' / 'assistant-ui' / 'elements' / 'option-list.tsx').read_text(
        encoding='utf-8'
    )
    assert 'data-decision-card' in (SRC / 'components' / 'assistant-ui' / 'elements' / 'approval-card.tsx').read_text(
        encoding='utf-8'
    )


def test_a_settled_turn_keeps_a_receipt_and_the_stop_is_named():
    model = MODEL.read_text(encoding='utf-8')
    thread = THREAD.read_text(encoding='utf-8')
    assert 'settledAt?: number' in model and 'stopped?: boolean' in model
    assert 'item.stopped = true' in model, 'a stopped turn is not a generic error'
    assert 'data-slot="turn-receipt"' in thread
    assert 'ai.toolsUsed' in thread and 'ai.tokensUsed' in thread
    assert 'ai.turnStopped' in thread and 'ai.turnInterrupted' in thread


def test_scrolled_up_shows_how_much_arrived():
    thread = THREAD.read_text(encoding='utf-8')
    assert 'data-slot="aui-new-count"' in thread
    assert 'aui_thread-viewport' in thread, 'the count reads the real viewport'
    assert 'setUnread' in thread and 'seen.current' in thread


def test_a_long_tool_reports_bounded_progress():
    runner = (ROOT / 'backend' / 'ai_host' / 'harness' / 'runner.py').read_text(encoding='utf-8')
    progress = (ROOT / 'backend' / 'ai_host' / 'harness' / 'progress.py').read_text(encoding='utf-8')
    model = MODEL.read_text(encoding='utf-8')
    tool = (SRC / 'components' / 'assistant-ui' / 'elements' / 'tool-fallback.aui.tsx').read_text(encoding='utf-8')
    assert "'custom'" in runner, 'the runner consumes LangGraph custom events'
    assert 'tool_progress' in progress and '0.25' in progress, 'progress is throttled, not a token stream'
    assert "type === 'tool_progress'" in model, 'the panel folds progress into the running tool'
    assert 'data-slot="tool-progress"' in tool, 'the card draws the stage and the tail'
    assert 'progress={progress}' in tool
    py = (ROOT / 'backend' / 'ai' / 'tools' / 'python.py').read_text(encoding='utf-8')
    assert 'on_output=on_output' in py, 'python_run streams its stdout lines'


def test_the_palette_and_image_paste_are_keyboard_first():
    app = (SRC / 'App.tsx').read_text(encoding='utf-8')
    palette = (SRC / 'CommandPalette.tsx').read_text(encoding='utf-8')
    thread = THREAD.read_text(encoding='utf-8')
    assert 'CommandPalette' in app and "event.key.toLowerCase() === 'k'" in app
    assert 'data-slot="ai-command-palette"' in palette
    assert "event.key === 'Escape'" in palette and "event.key === 'Enter'" in palette
    assert 'aria-selected={index === active}' in palette, 'the active row is announced'
    assert 'clipboardData.files' in thread and 'composer.addAttachment(file)' in thread


def test_a_user_message_can_branch_without_rewriting_the_source():
    session = SESSION.read_text(encoding='utf-8')
    service = SERVICE.read_text(encoding='utf-8')
    thread = THREAD.read_text(encoding='utf-8')
    assert '/branch' in session and 'session.branch(messageId)' in thread
    assert 'def branch(' in service and 'update_state(' in service
    assert 'delete_conversation(new' in service, 'a failed seed must not leave a half branch'


def test_a_selection_becomes_a_quote_on_the_next_turn():
    thread = THREAD.read_text(encoding='utf-8')
    session = SESSION.read_text(encoding='utf-8')
    workspace = WORKSPACE.read_text(encoding='utf-8')
    assert 'data-slot="ai-selection-quote"' in thread and 'session.setQuote(spot.text)' in thread
    assert 'selection: quote' in session
    assert "payload.get('selection')" in workspace, 'the selected text is bounded and prepended'


def test_plan_mode_is_read_only_and_the_ledger_is_visible():
    session = SESSION.read_text(encoding='utf-8')
    runner = (ROOT / 'backend' / 'ai_host' / 'harness' / 'runner.py').read_text(encoding='utf-8')
    tools = (ROOT / 'backend' / 'ai_host' / 'harness' / 'tools.py').read_text(encoding='utf-8')
    studio = (SRC / 'panels' / 'studio' / 'sections.tsx').read_text(encoding='utf-8')
    assert 'agent_mode: config.mode' in session and 'setMode' in session
    assert "read_only=self.agent_mode == 'plan'" in (SERVICE.read_text(encoding='utf-8'))
    assert "context['read_only'] = True" in runner
    assert "split(':', 1)[0] in ('write', 'exec')" in tools
    assert "section === 'artifacts'" in studio and 'loadArtifacts' in studio


def test_dataset_and_run_rows_can_be_dragged_into_the_panel():
    app = (SRC / 'App.tsx').read_text(encoding='utf-8')
    datasets = (ROOT / 'backend' / 'static' / 'js' / 'panels' / 'datasets.js').read_text(encoding='utf-8')
    runs = (ROOT / 'backend' / 'static' / 'js' / 'panels' / 'runs.js').read_text(encoding='utf-8')
    runs_drag = (ROOT / 'backend' / 'static' / 'js' / 'panels' / 'runs-drag.js').read_text(encoding='utf-8')
    assert 'application/x-cixi-ref' in app and 'session.addReference' in app
    assert 'ondragstart="datasetManager.dragStart(event)"' in datasets
    assert 'ondragstart="runsManager.dragStart(event)"' in runs
    assert "setData('application/x-cixi-ref'" in datasets
    assert "setData('application/x-cixi-ref'" in runs_drag
