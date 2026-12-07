"""Project a harness turn into the store the panel already reads.

The new engine streams events; the panel reads conversations, messages and a numbered event log.
This module is the join between them, and it deliberately uses the EXISTING store API: the store is
the last piece of the old engine still in use, and re-implementing its tables before the UI can render
one new-engine turn would put the cart before the horse. P5 replaces the store behind the same calls.

A turn is written twice on purpose:

* every event is appended as it arrives, with the store's own ``seq``, so a reload can replay from
  ``after=seq`` exactly like the old engine;
* the assistant message is kept as ONE row per turn: it first appears as soon as there is something
  to show, is refreshed at most once a second while it streams, and is settled at the end. A crash
  therefore leaves the partial answer (marked ``interrupted`` at boot), not an empty turn.

The projector never invents a state: ``streaming``, ``awaiting_user``, ``settled`` and ``interrupted``
are the four the panel already understands.
"""

from __future__ import annotations

import time
import uuid

from ai_host.harness.attachments import transcript_blocks

#: Block kinds the transcript renderer knows. A plan is a block; a tool call is a block; raw events
#: are not, and putting one in a message would render as an unknown card.
_TEXT = 'text'
_THINKING = 'thinking'
_TOOL_USE = 'tool_use'
_TOOL_RESULT = 'tool_result'
_PLAN = 'plan'
_ERROR = 'error'


def _new(prefix: str) -> str:
    return f'{prefix}_{uuid.uuid4().hex[:20]}'


class Projector:
    """One turn's writer. Build a new one per turn; it carries no state between turns."""

    def __init__(
        self,
        store,
        *,
        account: str,
        conversation_id: str = '',
        title: str = '',
        provider: str = '',
        model: str = '',
        project: str | None = None,
    ):
        self.store = store
        self.account = str(account or 'default')
        self.conversation_id = str(conversation_id or '')
        self.title = str(title or '')
        self.provider = str(provider or '')
        self.model = str(model or '')
        self._usage: dict | None = None
        #: ``None`` means "this caller has no opinion" (a retry or a resumed card): the conversation
        #: keeps the project it was opened in. A string is the tag a NEW conversation gets, and the
        #: tag an existing one must already have.
        self.project = None if project is None else str(project or '')
        self.turn_id = ''
        self._blocks: list[dict] = []
        self._message_id = ''
        self._last_flush = 0.0

    def ensure_conversation(self) -> str:
        if self.conversation_id:
            return self.conversation_id
        row = self.store.create_conversation(self.account, title=self.title, project=self.project or '')
        self.conversation_id = str(row.get('id') or '')
        return self.conversation_id

    def _refuse_other_project(self) -> None:
        """A conversation belongs to the project it was opened in; continuing it elsewhere is a fork.

        The panel cannot list another project's conversations, so this only fires for a stale page
        or a hand-made request — and a transcript that silently grew under a different project would
        be the kind of quiet mixing this whole scope switch exists to prevent.
        """
        from ai_host.harness.errors import HarnessError
        from i18n import t

        row = self.store.get_conversation(self.conversation_id, self.account)
        if row and str(row.get('project') or '') != str(self.project or ''):
            raise HarnessError(
                t('conversation.otherProject'),
                kind='refused',
                key='conversation.otherProject',
            )

    def resume_turn(self, turn_id: str) -> None:
        """Continue a turn that paused: same turn row, a fresh assistant message for the continuation."""
        self.turn_id = str(turn_id or '')
        self._blocks = []
        self._message_id = ''
        self._last_flush = 0.0
        if self.turn_id:
            self.store.set_turn_state(self.turn_id, 'streaming')

    def start_turn(self, text: str, attachments: list | None = None, *, record_user: bool = True) -> str:
        """Open the turn, record the user's message, and mark the turn streaming."""
        if self.conversation_id and self.project is not None:
            self._refuse_other_project()
        conversation = self.ensure_conversation()
        # The conversation's brain is its last turn's. `/answer`, `/retry` and a reopened chat all
        # read this row; when it named the provider the conversation was CREATED with, a card
        # answered after the composer moved resumed on that provider while the panel sent the new
        # one's key. A runtime turn has no provider here (`self.provider` is blank) and records
        # itself through `set_conversation_runtime` instead.
        if self.provider:
            self.store.patch_conversation(conversation, self.account, provider=self.provider, model=self.model)
        self.turn_id = _new('turn')
        self.store.create_turn(
            self.turn_id,
            conversation,
            self.account,
            provider=self.provider,
            model=self.model,
        )
        if record_user:
            blocks = [{'type': 'text', 'text': str(text or '')}]
            # The transcript needs the file's name, never its extracted text or base64 image: the
            # model received those above, and storing them made every conversation read ship them
            # back to the browser (a 10 MB data URL in one message row).
            blocks.extend(transcript_blocks(attachments))
            self.store.append_message(conversation, self.turn_id, 'user', blocks)
        self.store.set_turn_state(self.turn_id, 'streaming')
        return self.turn_id

    def record(self, event: dict) -> None:
        """Append one event and fold it into the assistant message being built."""
        if not self.turn_id or not isinstance(event, dict):
            return
        self.store.append_turn_event(self.turn_id, event)
        kind = str(event.get('type') or '')
        if kind == 'text' and event.get('text'):
            self._text(str(event['text']))
            self._flush_streaming()
        elif kind == 'thinking' and event.get('text'):
            # A reasoning chain arrives one token at a time; one block per token would bloat the
            # stored message, exactly like text does, so consecutive deltas are one block.
            if self._blocks and self._blocks[-1].get('type') == _THINKING:
                self._blocks[-1]['text'] = str(self._blocks[-1].get('text') or '') + str(event['text'])
            else:
                self._blocks.append({'type': _THINKING, 'text': str(event['text'])})
            self._flush_streaming()
        elif kind == 'tool_start':
            self._blocks.append(
                {
                    'type': _TOOL_USE,
                    'id': str(event.get('call_id') or ''),
                    'name': str(event.get('tool') or ''),
                    'input': event.get('arguments') or {},
                }
            )
            self._flush_streaming()
        elif kind == 'tool_result':
            self._blocks.append(
                {
                    'type': _TOOL_RESULT,
                    'tool_use_id': str(event.get('call_id') or ''),
                    'content': event.get('content'),
                    'is_error': not bool(event.get('ok', True)),
                }
            )
            self._flush_streaming()
        elif kind == 'plan':
            self._blocks.append({'type': _PLAN, 'steps': list(event.get('steps') or [])})
        elif kind == 'question':
            call_id = str(event.get('call_id') or '')
            questions = list(event.get('questions') or [])
            tool_call_id = str(event.get('tool_call_id') or '')
            # The tool call that asked is already a block: the engine streams its tool_start before
            # the interrupt names the pending call. Writing a second block here showed TWO cards,
            # and the answer (which arrives under the tool-call id) never answered the second one,
            # so a reload asked the same question again.
            target = next(
                (
                    block
                    for block in reversed(self._blocks)
                    if block.get('type') == _TOOL_USE and block.get('id') == tool_call_id
                ),
                None,
            )
            if target is not None:
                target['pending_id'] = call_id
                # Keep the tool's own arguments: the approval card reads `summary`/`detail` from
                # them, and replacing the input with only the questions lost the exact operation a
                # reloaded consent card was asking about.
                target['input'] = {**(target.get('input') or {}), 'questions': questions}
            else:
                self._blocks.append(
                    {
                        'type': _TOOL_USE,
                        'id': call_id,
                        'name': 'ask_user_question',
                        'input': {'questions': questions},
                        'pending_id': call_id,
                    }
                )
            # The card and the turn pause arrive together; persist the questions with it so a
            # reload between this event and `paused` still finds the card's wording.
            self._flush_streaming(force=True)
        elif kind == 'usage':
            usage = dict(event.get('usage') or {})
            self._usage = usage
            self.store.record_usage(
                self.account,
                self.conversation_id,
                self.provider,
                self.model,
                prompt=int(usage.get('prompt_tokens') or 0),
                completion=int(usage.get('completion_tokens') or 0),
                cached=int(usage.get('cached_tokens') or 0),
                reasoning=int(usage.get('reasoning_tokens') or 0),
            )
        elif kind == 'paused':
            reason = str(event.get('reason') or '')
            self._write_message('done', stop_reason=reason)
            self.store.set_turn_state(self.turn_id, 'awaiting_user')
        elif kind == 'done':
            stop_reason = str(event.get('stop_reason') or 'stop')
            self._write_message('done', stop_reason=stop_reason)
            self.store.set_turn_state(self.turn_id, 'settled', stop_reason=stop_reason)
        elif kind == 'error':
            message = str(event.get('message') or event.get('error') or '')[:500]
            # A turn that failed before its first token has no block to write, so the transcript
            # showed a user message and nothing else: a reload could not tell why the answer never
            # came. The failure itself is the turn's one assistant row.
            if not self._blocks:
                self._blocks.append({'type': _ERROR, 'text': message})
            self._write_message('error', error=message)
            self.store.set_turn_state(self.turn_id, 'interrupted', error=message)

    def pending(
        self,
        call_id: str,
        questions: list,
        *,
        tool: str = 'ask_user_question',
        kind: str = 'question',
        tool_call_id: str = '',
    ) -> None:
        """Persist the call a reload needs in order to show the same card again.

        ``tool_call_id`` is the model's tool-call id of the block the card belongs to; without it a
        reload can still find the bubble by looking at the assistant row that asked.
        """
        if not self.turn_id:
            return
        self.store.save_pending_call(
            call_id=str(call_id),
            conversation_id=self.conversation_id,
            account=self.account,
            turn_id=self.turn_id,
            kind=kind,
            tool=tool,
            args={'questions': list(questions or []), 'tool_call_id': str(tool_call_id or '')},
            provider=self.provider,
            model=self.model,
        )

    def artifact(self, kind: str, payload: dict) -> dict:
        """Persist an artifact so the card's Apply button has something to apply."""
        return self.store.save_artifact(self.account, self.conversation_id, str(kind), dict(payload or {}))

    def _text(self, text: str) -> None:
        if self._blocks and self._blocks[-1].get('type') == _TEXT:
            block = self._blocks[-1]
            block['text'] = str(block.get('text') or '') + text
            return
        self._blocks.append({'type': _TEXT, 'text': text})

    def _flush_streaming(self, force: bool = False) -> None:
        """Keep a partial answer on disk at most one second behind the stream.

        The first token writes the row immediately; a crash then leaves a ``streaming`` row that
        boot recovery marks ``interrupted`` with the text it reached, instead of no answer at all.
        """
        now = time.monotonic()
        if self._message_id and not force and now - self._last_flush < 1.0:
            return
        self._last_flush = now
        self._write_message('streaming')

    def _write_message(self, status: str = 'done', *, error: str = '', stop_reason: str = '') -> None:
        if not self._blocks:
            return
        meta: dict = {}
        if self._usage:
            meta['usage'] = self._usage
        if error:
            meta['error'] = error
        if stop_reason:
            meta['stop_reason'] = stop_reason
        if self._message_id:
            self.store.update_message(self._message_id, blocks=self._blocks, meta=meta, status=status)
            return
        row = self.store.append_message(
            self.conversation_id,
            self.turn_id,
            'assistant',
            self._blocks,
            meta=meta or None,
            status=status,
        )
        self._message_id = str(row.get('id') or '')
