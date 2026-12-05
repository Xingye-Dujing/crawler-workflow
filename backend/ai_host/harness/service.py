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

from ai_host.harness.errors import HarnessError
from ai_host.harness.projector import Projector
from ai_host.harness.runner import HarnessRunner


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

    def _runner(self, projector, tool_context=None):
        return HarnessRunner(
            self.graph,
            self.thread_id,
            max_tool_result_chars=self.max_tool_result_chars,
            guidance=(self.store, projector.turn_id),
            turn_id=projector.turn_id,
            tool_context=tool_context,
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
        projector.start_turn(text, attachments)
        self.conversation_id = projector.conversation_id
        runner = self._runner(projector, tool_context)
        self.runner = runner
        return self._pump(runner.ask(text, attachments, pinned=pinned), projector)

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
        projector.start_turn(text, record_user=False)
        self.conversation_id = projector.conversation_id
        runner = self._runner(projector)
        self.runner = runner
        return self._pump(runner.ask(text), projector)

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
            raise ValueError('no paused turn to answer')
        projector = Projector(
            self.store,
            account=self.account,
            conversation_id=self.conversation_id,
            provider=self.provider,
            model=self.model,
        )
        projector.resume_turn(turn_id)
        runner = self._runner(projector)
        self.runner = runner
        return self._pump(runner.answer(call_id, value), projector)

    def _pump(self, events, projector: Projector):
        try:
            for event in events:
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
                yield event
        finally:
            # This generator is the turn's driver, so it stops being one when it ends — settled,
            # failed (an ancient turn left streaming by a crash), or abandoned by a disconnect.
            # A reconnecting reader asks `_drives`, and it must not be told to wait on THIS object.
            self.runner = None
