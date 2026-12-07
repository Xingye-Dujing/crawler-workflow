"""One harness conversation: a turn in, panel events out, everything written to the store.

This is the unit the HTTP layer will call. It owns the two joins that are easy to get wrong:

* the conversation id is created on the first turn and then used as the thread id, so a resumed turn
  finds the same checkpoint;
* an artifact event gets its persisted id stamped on it before it is yielded, because the card's
  Apply button addresses the store row, not the payload the model wrote.

The service never builds a graph or a provider: those arrive ready. A factory that resolves the
account's provider and directory belongs above this class, which keeps it testable with a scripted
model and a temporary store.
"""

from __future__ import annotations

import contextlib
import threading

from langchain_core.messages import AIMessage, HumanMessage

from ai_host.harness.errors import HarnessError
from ai_host.harness.projector import Projector
from ai_host.harness.runner import HarnessRunner
from ai_host.store._compat import block_text, new_id

#: One conversation may have one live turn. The check and the row that claims it are one section,
#: so two tabs sending at the same moment cannot both start a turn.
_TURN_LOCK = threading.RLock()


def read_turn_events(store, turn_id: str, after: int = 0, drives=None):
    """Replay a turn's durable log, then stop when it leaves the running states.

    ``drives`` answers whether a live runner owns the turn in THIS process. A reader that finds no
    driver settles the turn once, instead of waiting on a stream nothing drives.
    """
    import time

    cursor = int(after or 0)
    while True:
        for item in store.turn_events(turn_id, cursor):
            cursor = int(item.get('seq') or cursor)
            yield item
        turn = store.get_turn(turn_id)
        if not turn:
            return
        state = str(turn.get('state') or '')
        if state in ('settled', 'interrupted', 'awaiting_user'):
            for item in store.turn_events(turn_id, cursor):
                yield item
            return
        if drives is None or not drives(turn):
            store.settle_turn(turn_id)
            for item in store.turn_events(turn_id, cursor):
                yield item
            return
        time.sleep(0.2)


class HarnessService:
    def __init__(
        self,
        store,
        graph,
        *,
        account: str,
        conversation_id: str = '',
        provider: str = '',
        model: str = '',
        title: str = '',
        max_tool_result_chars: int = 0,
        context_window: int = 0,
        agent_mode: str = 'build',
        bind_account=None,
        lang: str = '',
        cancel_event=None,
    ):
        self.store = store
        self.graph = graph
        self.account = str(account or 'default')
        self.conversation_id = str(conversation_id or '')
        self.provider = str(provider or '')
        self.model = str(model or '')
        self.title = str(title or '')
        self.runner = None
        self.max_tool_result_chars = int(max_tool_result_chars or 0)
        self.context_window = int(context_window or 0)
        self.agent_mode = 'plan' if str(agent_mode or '').strip().lower() == 'plan' else 'build'
        #: An external-agent turn blocks inside its node; Stop has to reach the child, not just the
        #: generator, so the event travels from here to the runtime's read loop.
        self.cancel_event = cancel_event
        #: A turn is driven on its own thread; that thread does not inherit the request's account
        #: or language, so whoever starts it passes the host's binder here.
        self._bind_account = bind_account
        self._lang = str(lang or '')
        self._lock = threading.RLock()

    def _runner(self, projector, tool_context=None):
        return HarnessRunner(
            self.graph,
            self.thread_id,
            max_tool_result_chars=self.max_tool_result_chars,
            context_window=self.context_window,
            read_only=self.agent_mode == 'plan',
            guidance=(self.store, projector.turn_id),
            turn_id=projector.turn_id,
            tool_context=tool_context,
            cancel_event=self.cancel_event,
        )

    @property
    def thread_id(self) -> str:
        return f'{self.account}:{self.conversation_id}'

    def turn(
        self,
        text: str,
        attachments: list | None = None,
        pinned: list[tuple[str, str]] | None = None,
        tool_context: dict | None = None,
        project: str | None = None,
    ):
        """Start one turn and return its event iterator (the conversation id is set before returning)."""
        projector = Projector(
            self.store,
            account=self.account,
            conversation_id=self.conversation_id,
            title=self.title or str(text or '')[:40],
            provider=self.provider,
            model=self.model,
            project=project,
        )
        with _TURN_LOCK:
            self._refuse_while_running(projector.conversation_id)
            projector.start_turn(text, attachments)
            self.conversation_id = projector.conversation_id
            runner = self._runner(projector, tool_context)
            return self._start(runner.ask(text, attachments, pinned=pinned), projector, runner)

    def retry_turn(self, text: str):
        """Re-run the last user text as a new turn without writing a second user row."""
        projector = Projector(
            self.store,
            account=self.account,
            conversation_id=self.conversation_id,
            title=self.title,
            provider=self.provider,
            model=self.model,
        )
        with _TURN_LOCK:
            self._refuse_while_running(projector.conversation_id)
            projector.start_turn(text, record_user=False)
            self.conversation_id = projector.conversation_id
            runner = self._runner(projector)
            return self._start(runner.ask(text), projector, runner)

    def _refuse_while_running(self, conversation_id: str) -> None:
        if not conversation_id:
            return
        from i18n import t

        active = self.store.active_turn(conversation_id, self.account)
        if active:
            raise HarnessError(t('ai.turnRunning'), kind='refused', key='ai.turnRunning', status=409)
        if self.store.pending_calls(conversation_id, self.account):
            raise HarnessError(t('ai.turnPaused'), kind='refused', key='ai.turnPaused', status=409)

    def answer(self, call_id: str, value):
        """Continue the conversation's paused turn with one card's answer."""
        # `active_turn` excludes `awaiting_user` by design: a paused turn is not a running stream,
        # its durable card is the pending call. The pending row is therefore the precise source of
        # the turn id — and the fallback only covers a card that was answered twice.
        turn_id = ''
        for row in self.store.pending_calls(self.conversation_id, self.account):
            if str(row.get('call_id') or '') == str(call_id):
                turn_id = str(row.get('turn_id') or '')
                break
        if not turn_id:
            for row in self.store.list_turns(self.conversation_id, self.account, limit=5):
                if str(row.get('state') or '') == 'awaiting_user':
                    turn_id = str(row.get('id') or '')
                    break
        if not turn_id:
            from i18n import t

            raise HarnessError(t('ai.answerStale'), kind='refused', key='ai.answerStale', status=409)
        claimed = self.store.claim_pending_call(str(call_id or ''), self.account)
        if not claimed:
            from i18n import t

            raise HarnessError(t('ai.answerStale'), kind='refused', key='ai.answerStale', status=409)
        projector = Projector(
            self.store,
            account=self.account,
            conversation_id=self.conversation_id,
            provider=self.provider,
            model=self.model,
        )
        projector.resume_turn(turn_id)
        after = self.store.last_turn_event_seq(turn_id)
        runner = self._runner(projector)
        try:
            events = runner.answer(call_id, value)
        except KeyError as exc:
            # The claim deleted the durable card, but the runner has no pending call for it (a
            # checkpoint that does not hold the interrupt). Put the card and the turn's state back:
            # the turn stays `awaiting_user`, so a card nobody can see is a turn nobody can finish.
            self.store.restore_pending_call(claimed)
            self.store.set_turn_state(turn_id, 'awaiting_user')
            from i18n import t

            raise HarnessError(t('ai.answerStale'), kind='refused', key='ai.answerStale', status=409) from exc
        except ValueError as exc:
            # One interrupt carrying several actions cannot be answered one card at a time; the
            # card stays so the reader can see the turn is still waiting, not silently dropped.
            self.store.restore_pending_call(claimed)
            self.store.set_turn_state(turn_id, 'awaiting_user')
            from i18n import t

            raise HarnessError(
                t('ai.answerUnsupported'), kind='refused', key='ai.answerUnsupported', status=409
            ) from exc
        return self._start(events, projector, runner, after=after)

    def _edit(self, cut: int, rows: list[dict], message_id: str) -> dict:
        source = self.store.get_conversation(self.conversation_id, self.account) or {}
        title = f'{source.get("title") or "会话"}（分支）'
        new = self.store.create_conversation(
            self.account,
            title=title,
            project=str(source.get('project') or ''),
            mode=str(source.get('mode') or 'build'),
        )
        self.store.patch_conversation(
            new['id'],
            self.account,
            provider=str(source.get('provider') or self.provider or ''),
            model=str(source.get('model') or self.model or ''),
            skills=source.get('skills') or [],
            workspace_dir=str(source.get('workspace_dir') or ''),
            workspace_group=str(source.get('workspace_group') or ''),
            workspace_label=str(source.get('workspace_label') or ''),
        )
        # A branch of an external-agent conversation keeps the same brain: its provider column names
        # the runtime, and the scope the owner last chose.
        self.store.set_conversation_runtime(
            new['id'], self.account, str(source.get('runtime') or ''), str(source.get('scope') or '')
        )
        turns: dict[str, str] = {}
        prefix = rows[:cut]
        for row in prefix:
            old_turn = str(row.get('turn_id') or '')
            new_turn = turns.get(old_turn)
            if not new_turn:
                new_turn = new_id('turn')
                turns[old_turn] = new_turn
                self.store.create_turn(
                    new_turn,
                    new['id'],
                    self.account,
                    provider=str(source.get('provider') or ''),
                    model=str(source.get('model') or ''),
                )
                self.store.set_turn_state(new_turn, 'settled')
            self.store.append_message(
                new['id'],
                new_turn,
                str(row.get('role') or ''),
                row.get('blocks') or [],
                meta=row.get('meta') or None,
                status=str(row.get('status') or 'done'),
            )
        messages = []
        for row in prefix:
            text = block_text(row.get('blocks') or [])
            if not text.strip():
                continue
            messages.append(HumanMessage(content=text) if row.get('role') == 'user' else AIMessage(content=text))
        try:
            self.graph.update_state(
                {'configurable': {'thread_id': f'{self.account}:{new["id"]}'}}, {'messages': messages}
            )
        except Exception as exc:
            self.store.delete_conversation(new['id'], self.account)
            from i18n import t

            raise HarnessError(t('ai.branchFailed', detail=str(exc)[:200]), key='ai.branchFailed') from exc
        return {
            'conversation': self.store.get_conversation(new['id'], self.account),
            'branched_from': self.conversation_id,
            'message_id': message_id,
        }

    def branch(self, message_id: str) -> dict:
        """Copy the transcript before ``message_id`` into a new thread, leaving the source intact."""
        rows = self.store.list_messages(self.conversation_id)
        cut = next((index for index, row in enumerate(rows) if str(row.get('id') or '') == str(message_id or '')), None)
        if cut is None:
            from i18n import t

            raise HarnessError(t('ai.branchUnknown'), key='ai.branchUnknown', status=404)
        return self._edit(cut, rows, message_id)

    def _start(self, events, projector: Projector, runner, after: int = 0):
        """Drive the turn on its own thread and return a reader over its durable event log.

        The HTTP response used to be the driver: closing the tab, switching conversations or a
        dropped connection closed the generator, and the turn was settled as interrupted. The turn
        now belongs to this process until it ends, so a long tool call survives navigation and a
        reattach is a pure reader (``subscribe``) of the same events.
        """
        with self._lock:
            self.runner = runner
        turn_id = projector.turn_id

        def drive():
            if self._bind_account is not None:
                with contextlib.suppress(Exception):
                    # A binder that cannot resolve the account must not kill the turn.
                    self._bind_account(self.account, self._lang)
            try:
                self._drive(events, projector)
            finally:
                with self._lock:
                    if self.runner is runner:
                        self.runner = None

        threading.Thread(target=drive, name=f'ai-turn-{turn_id}', daemon=True).start()
        return self.subscribe(turn_id, after)

    def subscribe(self, turn_id: str, after: int = 0):
        """Read this service's turn from its durable log; safe to call from another request."""
        return read_turn_events(self.store, turn_id, after, self._drives)

    def _drives(self, turn: dict) -> bool:
        """Is this turn's runner alive in this process?"""
        with self._lock:
            runner = self.runner
        return str(getattr(runner, 'turn_id', '') or '') == str(turn.get('id') or '')

    def _note_circuit(self, event) -> None:
        """A finished turn tells the provider circuit what the next turn should assume."""
        from ai.providers import circuit

        circuit.note_event(self.account, self.provider, event)

    def _drive(self, events, projector: Projector) -> None:
        try:
            for event in events:
                self._note_circuit(event)
                self._record(event, projector)
        except Exception as exc:
            # A turn that dies without a terminal event would stay `streaming` until a reader
            # notices no runner; record the failure as the event the panel already knows.
            with contextlib.suppress(Exception):
                projector.record({'type': 'error', 'message': str(exc) or type(exc).__name__})

    def _record(self, event, projector: Projector) -> None:
        kind = str(event.get('type') or '')
        if kind == 'question':
            projector.pending(
                str(event.get('call_id') or ''),
                list(event.get('questions') or []),
                tool_call_id=str(event.get('tool_call_id') or ''),
            )
        elif kind == 'tool_result':
            # A recipe closes its current step only when the tool that ran is the one it names.
            from ai_host.harness.recipes import RecipeRuns

            # A refused recipe observation must not abort the turn; the model still gets the
            # tool result and the run stays where it was.
            with contextlib.suppress(HarnessError):
                RecipeRuns(self.store, self.conversation_id, self.account).observe(
                    str(event.get('tool') or ''), event.get('content'), not bool(event.get('ok', True))
                )
        elif kind == 'artifact':
            artifact = dict(event.get('artifact') or {})
            row = projector.artifact(str(artifact.get('kind') or ''), artifact.get('payload') or {})
            artifact['id'] = str(row.get('id') or '')
            event = {**event, 'artifact': artifact}
        projector.record(event)
