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
    assert "post('/steer'" in session, 'mid-turn guidance uses the existing route'
    assert 'pending.length' in session and 'ai.answerPendingFirst' in session, 'a paused turn is answered first'
    assert 'queueHold' in session and 'row.conversation === activeId' in session, 'the queue is per conversation'
    thread = THREAD.read_text(encoding='utf-8')
    assert 'session.stop(false)' in thread, 'Mod+Enter stops and then sends the queued text'
    assert 'session.queueMessage(state.text)' in thread, 'Enter queues without a round trip'
    assert 'aui.composer.setText("")' in thread, 'a queued message leaves the composer'


def test_each_conversation_keeps_its_own_composer_draft():
    """The composer belongs to the thread runtime, which is disposed on a switch. One draft per
    conversation (the blank chat included) must survive the round trip, and a sent draft must not
    come back when the reader starts a new chat."""
    drafts = (SRC / 'ComposerDrafts.tsx').read_text(encoding='utf-8')
    assert 'new Map<string, string>()' in drafts
    assert 'aui.threads.getState().mainThreadId !== key' in drafts, (
        'restore only after the new thread runtime replaced the disposed one'
    )
    assert 'aui.composer.setText(wanted)' in drafts
    assert 'ready.current === key' in drafts, 'the leaving thread must not write under the new key'
    app = (SRC / 'App.tsx').read_text(encoding='utf-8')
    assert 'threadId: session.activeId || NEW_CHAT_ID' in app, 'the blank chat is a keyed draft too'
    assert '<ComposerDrafts session={session} />' in app
    assert 'clearComposerDraft(session.activeId)' in app, 'a send consumes its draft'
    session = SESSION.read_text(encoding='utf-8')
    assert 'export const NEW_CHAT_ID' in session
    assert 'switchDraftContext' in session and 'forgetDraftContext' in session
    for call in (
        "switchDraftContext(activeRef.current, '')",
        'switchDraftContext(previous.id, id)',
        'switchDraftContext(activeRef.current, id)',
    ):
        assert call in session, f'a conversation switch bypasses the draft context: {call}'
    assert session.count('if (fromComposer) forgetDraftContext(draftKey)') == 2, (
        'both the queued and the live send consume the composer draft'
    )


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


def test_a_failed_stream_is_an_error_with_its_reason():
    """`cutStream` flips running to interrupted, so testing the status *after* it made the error
    branch dead: a dropped connection read as a generic interruption with no reason on the bubble."""
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    start = session.index("if ((failure as Error).name === 'AbortError')")
    catch = session[start : start + 700]
    assert catch.index("item.status = 'error'") < catch.index('cutStream(item)'), (
        'the failure sets its own status and message before any generic cut'
    )
    assert 'item.error = (failure as Error).message' in catch


def test_a_traced_conversation_survives_the_boot_loader_and_a_switch():
    """A run trace opened while the panel was closed is replayed as a command; `/bootstrap` may
    answer afterwards and used to reopen the last stored conversation over it. The follow loop also
    painted a stale response after the reader switched away."""
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    assert 'prefs.conversation && !activeRef.current' in session, 'the boot loader must not override a choice'
    follow = session[session.index('const followConversation = useCallback') : session.index('const mountGroup')]
    assert 'followRef.current !== id' in follow or 'if (activeRef.current !== id) return' in follow, (
        'a followed trace must not paint over another chat'
    )
    assert 'switchDraftContext(activeRef.current, id)' in follow and 'setQueueHold(false)' in follow
    embed = (SRC / 'embed.ts').read_text(encoding='utf-8')
    assert "if (command.type === 'open-conversation') reveal()" in embed, (
        'a page entry point opens the dock before sending its command'
    )
    bridge = (SRC / 'CommandBridge.tsx').read_text(encoding='utf-8')
    assert 'return () => setAiBusy(false)' in bridge, 'closing the dock must not leave the page thinking a turn runs'


def test_a_card_is_answered_with_the_conversation_key_not_the_pickers():
    """`/answer` and `/retry` read the conversation/turn provider; the picker names the next turn.
    A mid-pause switch used to hand provider A the key of provider B."""
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    assert 'const storedProviderKey = useCallback' in session
    answer = session[session.index('const answer = useCallback') : session.index('function findOwner')]
    assert 'api_key: stored.key' in answer
    retry = session[session.index('const retry = useCallback') : session.index('const updateConfig')]
    assert 'api_key: stored.key' in retry and 'loadPrefs().localOnly' in retry


def test_a_queued_turn_keeps_its_references_and_quote():
    """A message typed during a turn is still the message the reader composed.

    The queue used to store only text/files, so the @ references and the selected quote were lost
    when the turn ended (and a later reference could be attached to the queued message instead).
    """
    session = SESSION.read_text(encoding='utf-8')
    assert 'references: Reference[]' in session and 'quote: string' in session
    assert 'const attached = carried ? carried.references : references' in session
    assert 'const selection = carried ? carried.quote : quote' in session
    assert 'references: attached.map' in session and 'context: selection ? { selection }' in session
    assert 'fromComposer: false' in session
    thread = THREAD.read_text(encoding='utf-8')
    assert 'row.references.length' in thread and '!row.quote' in thread, (
        'a queued turn with context is not offered as a text-only steer'
    )


def test_choosing_a_provider_leaves_the_external_runtime():
    """Settings used to call updateConfig({provider}) without clearing runtime; the composer then
    named the old agent while the panel displayed the new provider."""
    session = SESSION.read_text(encoding='utf-8')
    assert 'patch.provider !== undefined && patch.runtime === undefined' in session
    assert "next.runtime = ''" in session
    settings = (SRC / 'Settings.tsx').read_text(encoding='utf-8')
    assert 'disabled={Boolean(runtime)}' in settings and 'ai.runtimeTestUnavailable' in settings


def test_a_quote_and_a_stopped_queue_do_not_cross_conversations():
    session = (SRC / 'useAiSession.ts').read_text(encoding='utf-8')
    new_chat = session[session.index('const newChat = useCallback') : session.index('const patchAssistant')]
    open_chat = session[session.index('const openConversation = useCallback') : session.index('const loadEarlier')]
    for body in (new_chat, open_chat):
        assert 'switchDraftContext(' in body, 'a switch must park the leaving draft and paint the arriving one'
    assert 'switchDraftContext' in session and 'draftContexts.current.get(to || NEW_CHAT_ID)' in session
    assert 'setQueueHold(false)' in new_chat
    # A stop is a fact about the conversation it happened in: returning to it keeps the hold, while
    # another conversation starts unheld.
    assert 'setQueueHold(queueHoldFor.current === id)' in open_chat


def test_a_streaming_turn_releases_the_composer_when_the_reader_switches():
    """An aborted stream no longer owns the controller, so its `finally` skips the flag reset. Only
    `stopStream` can clear them; without that a switch left the composer in 运行中 forever."""
    session = SESSION.read_text(encoding='utf-8')
    start = session.index('const stopStream = useCallback')
    body = session[start : start + 500]
    assert 'setRunning(false)' in body and 'setStopping(false)' in body
    assert 'if (activeRef.current !== id) return' in session, 'a slow transcript cannot paint over the open one'
    assert 'failure.status === 404' in session, 'a deleted conversation falls back to a new chat'
    assert 'if (!owner)' in session, 'an answer with no card on screen is refused by name'


def test_a_failed_answer_puts_its_card_back():
    """The card is drawn from a tool block; a request that never reached the turn must not leave the
    server awaiting an answer the reader can no longer give."""
    session = SESSION.read_text(encoding='utf-8')
    body = session[session.index('const answer = useCallback') : session.index('function findOwner')]
    assert 'const decision = pendingRef.current.find' in body
    assert "if (outcome === 'failed')" in body
    assert 'block.pending = true' in body


def test_the_composer_survives_a_streamed_token():
    chat = (SRC / 'panels' / 'chat' / 'index.tsx').read_text(encoding='utf-8')
    assert 'const CHAT_COMPONENTS' in chat, 'the thread component identities must be stable'
    assert 'useMemo(() => () =>' not in chat, 'a component built per render remounts the composer on every token'
    monitors = (SRC / 'Monitors.tsx').read_text(encoding='utf-8')
    assert 'session.send(deliveryPrompt(event), [], () => void ack(event.id), {' in monitors, (
        'a delivery is acknowledged when its turn starts, not when it is queued'
    )
    assert 'fromComposer: false' in monitors, 'a delivery never steals the composer context'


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
    assert 'context: selection ? { selection }' in session
    assert "payload.get('selection')" in workspace, 'the selected text is bounded and prepended'


def test_plan_mode_is_read_only_and_the_ledger_is_visible():
    session = SESSION.read_text(encoding='utf-8')
    runner = (ROOT / 'backend' / 'ai_host' / 'harness' / 'runner.py').read_text(encoding='utf-8')
    tools = (ROOT / 'backend' / 'ai_host' / 'harness' / 'tools.py').read_text(encoding='utf-8')
    studio = (SRC / 'panels' / 'artifacts' / 'index.tsx').read_text(encoding='utf-8')
    assert 'agent_mode: chosen.mode' in session and 'setMode' in session
    assert "read_only=self.agent_mode == 'plan'" in (SERVICE.read_text(encoding='utf-8'))
    assert "context['read_only'] = True" in runner
    assert "split(':', 1)[0] in ('write', 'exec')" in tools
    assert '/artifacts' in studio and 'conversation_id' in studio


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
