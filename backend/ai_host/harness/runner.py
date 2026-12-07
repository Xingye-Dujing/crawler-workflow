"""One turn: LangGraph's stream turned into the events the panel already reads.

The runner owns exactly three things — the input it gives the graph, the events it projects, and the
pending call it remembers between an interrupt and an answer. It does not own conversation storage,
tool execution or the model; those belong to the graph and the domain.

Event names are the panel's, not LangGraph's: ``text``, ``thinking``, ``tool_draft``, ``tool_start``,
``tool_result``, ``question``, ``paused``, ``done``, ``error``. Keeping the projection here means a
second transport (AG-UI, later) maps the same internal events instead of re-reading LangGraph.
"""

from __future__ import annotations

import json
import re

from langchain_core.messages import ToolMessage
from langgraph.types import Command

from ai_host.harness.attachments import message_parts
from ai_host.harness.guidance import bind as bind_guidance
from ai_host.harness.guidance import reset as reset_guidance
from ai_host.harness.tools import bind_context, reset_context


def _blocks(content):
    """Text and reasoning out of a message chunk whose content may be a string or a block list."""
    if isinstance(content, str):
        if content:
            yield 'text', content
        return
    if not isinstance(content, list):
        return
    for block in content:
        if not isinstance(block, dict):
            continue
        kind = str(block.get('type') or '')
        if kind in ('text', 'output_text'):
            text = block.get('text')
            if text:
                yield 'text', str(text)
        elif kind in ('reasoning', 'thinking'):
            text = block.get('reasoning') or block.get('thinking') or block.get('text')
            if text:
                yield 'thinking', str(text)


def _failure_key(exc) -> tuple[str, int]:
    """A provider/transport exception as one catalogue key and its HTTP status.

    LangChain wraps a failed request in its own exception classes and the engine runs inside a
    generator: letting one escape the event stream meant the SSE never started and Flask answered
    a bare 500 for what is an ordinary "the gateway rejected the key". The classes are matched by
    name because the vendor packages are optional imports here, and a product error that already
    names itself keeps its key.
    """
    name = type(exc).__name__.lower()
    status = 0
    for attr in ('status_code', 'status'):
        try:
            status = int(getattr(exc, attr, 0) or 0)
        except (TypeError, ValueError):
            status = 0
        if status:
            break
    key = str(getattr(exc, 'key', '') or '')
    if key:
        return key, status
    if status in (401, 403) or 'authentication' in name or 'permissiondenied' in name:
        return 'ai.unauthorized', status
    if status == 402 or 'quota' in name:
        return 'ai.quota', status
    if status == 404 or 'notfound' in name:
        return 'ai.modelMissing', status
    if status == 429 or 'ratelimit' in name:
        return 'ai.rateLimit', status
    if status in (400, 422) or 'badrequest' in name or 'unprocessable' in name:
        return 'ai.badRequest', status
    if (
        isinstance(exc, (TimeoutError, ConnectionError))
        or 'timeout' in name
        or 'connection' in name
        or 'network' in name
    ):
        return 'ai.network', status
    if status >= 500 or 'internalserver' in name:
        return 'ai.server', status
    return ('ai.http', status) if status else ('ai.turnFailed', 0)


def failure_event(exc) -> dict:
    """One failed turn as the event the panel already renders, with the catalogue's sentence."""
    from i18n import t

    detail = str(exc)[:300]
    key, status = _failure_key(exc)
    # A product error already localized itself (it may need parameters of its own, which the
    # key alone cannot rebuild here), so its sentence travels as the message.
    localized = getattr(exc, 'localized', None)
    if callable(localized):
        try:
            return {'type': 'error', 'message': str(localized() or detail), 'detail': detail, 'status': status}
        except Exception:
            return {'type': 'error', 'message': detail, 'detail': detail, 'status': status}
    try:
        message = t(key, detail=detail, status=status)
    except Exception:  # a broken catalogue must not replace the failure with a formatting crash
        message = detail or key
    return {'type': 'error', 'key': key, 'message': message, 'detail': detail, 'status': status}


class HarnessRunner:
    """A projection of one thread's graph; safe to build per request, cheap to discard."""

    def __init__(
        self,
        graph,
        thread_id: str,
        *,
        max_tool_result_chars: int = 0,
        context_window: int = 0,
        read_only: bool = False,
        guidance=None,
        turn_id: str = '',
        tool_context: dict | None = None,
        cancel_event=None,
    ):
        self.graph = graph
        self.guidance = guidance
        self.turn_id = str(turn_id or '')
        self.max_tool_result_chars = int(max_tool_result_chars or 0)
        self.context_window = int(context_window or 0)
        self.read_only = bool(read_only)
        self.thread_id = str(thread_id)
        self.tool_context = dict(tool_context or {})
        self._cancel = cancel_event
        self._pending: dict[str, dict] = {}
        self._stopped = False
        # Usage is per MODEL CALL: LangChain repeats cumulative totals across the chunks of one
        # answer and starts a new total for the next call. Keep the max per message id, then sum.
        self._usage_calls: dict[str, dict[str, int]] = {}
        self._usage = {'prompt': 0, 'completion': 0, 'cached': 0, 'reasoning': 0}
        self._finish_reason = ''
        #: The model's tool-call id of the control tool it just called. The interrupt names its own
        #: pending call, so this is what lets ONE card carry both ids: the block keeps this id (the
        #: id its tool_result arrives under) and remembers the pending one for the answer.
        self._control_calls: dict[str, str] = {}

    @property
    def config(self) -> dict:
        return {'configurable': {'thread_id': self.thread_id, 'turn_id': self.turn_id}}

    def stop(self) -> None:
        """Ask the current stream to end at the next chunk. LangGraph has no hard cancel.

        A runtime turn blocks inside its node while the CLI streams, so the flag alone would not be
        seen until the prompt ended. The event is what the node's loop polls, and the runtime then
        cancels the prompt before closing the child.
        """
        self._stopped = True
        if self._cancel is not None:
            self._cancel.set()

    def ask(self, text: str, attachments: list | None = None, pinned: list[tuple[str, str]] | None = None):
        content = str(text or '')
        if pinned:
            body = '\n\n'.join(f'## {skill_id}\n{prompt}' for skill_id, prompt in pinned if prompt)
            if body:
                content = f'本轮已锁定技能（必须遵守）：\n\n{body}\n\n---\n\n{content}'
        if attachments:
            content = [{'type': 'text', 'text': content}] + message_parts(attachments)
        return self._run({'messages': [{'role': 'user', 'content': content}]})

    def resume(self, payload):
        return self._run(Command(resume=payload))

    def answer(self, call_id: str, value) -> object:
        """One card's answer, as the resume payload that card expects.

        Only single-action interrupts are accepted: the harness batches parallel approvals into one
        interrupt whose decisions are positional, and answering one of several without the others
        would apply a list of the wrong length. The panel shows one card per interrupt today.
        """
        pending = self._pending.pop(str(call_id), None)
        if pending is None:
            # A new process has an empty memory but the checkpoint still holds the interrupt.
            self._restore_pending()
            pending = self._pending.pop(str(call_id), None)
        if pending is None:
            raise KeyError(f'no pending call {call_id!r} on this thread')
        if pending['kind'] == 'approval':
            # A batch interrupt carries one decision per action, in the checkpoint's order. The
            # panel answers them together (a list keyed by question id) or with one verdict for the
            # whole batch; both fold to the same positional list. Refusing a batch left the card
            # unanswerable and the turn stuck in `awaiting_user`.
            if pending.get('group'):
                return self.resume({'decisions': self._decisions(pending, value)})
            approved = str(value).strip().lower() in {'approve', 'approved', 'yes', 'true', '1', '批准', '允许'}
            return self.resume({'decisions': [{'type': 'approve' if approved else 'reject'}]})
        return self.resume(value)

    @staticmethod
    def _decisions(pending: dict, value) -> list[dict]:
        """One approve/reject per action of a batch, in the order the interrupt registered them."""
        from ai_host.harness.control import approval_verdict

        group = [str(item) for item in pending.get('group') or []]
        if isinstance(value, list):
            chosen = {str(row.get('id') or ''): approval_verdict(row) for row in value if isinstance(row, dict)}
            picks = [chosen.get(call_id, False) for call_id in group]
        else:
            picks = [approval_verdict(value)] * len(group)
        return [{'type': 'approve' if pick else 'reject'} for pick in picks]

    def pending(self) -> list[dict]:
        return [{'call_id': key, **value} for key, value in self._pending.items()]

    def _run(self, payload):
        guidance_token = bind_guidance(*self.guidance) if self.guidance and self.turn_id else None
        context = dict(self.tool_context)
        if self.read_only:
            context['read_only'] = True
        context_token = bind_context(context)
        try:
            yield from self._stream(payload)
        except Exception as exc:  # one turn's failure is one event, never a 500 under a started stream
            yield failure_event(exc)
        finally:
            reset_context(context_token)
            if guidance_token is not None:
                reset_guidance(guidance_token)

    def _stream(self, payload):
        # Do not clear `_stopped` here: a Stop that lands between publishing the runner and this
        # generator's first chunk is a real user choice, and resetting it made the turn run on.
        if self._stopped:
            yield {'type': 'paused', 'reason': 'stopped'}
            return
        self._usage = {'prompt': 0, 'completion': 0, 'cached': 0, 'reasoning': 0}
        self._usage_calls = {}
        self._finish_reason = ''
        paused = False
        seen_calls: set[str] = set()
        drafts: dict[int, dict] = {}
        for mode, chunk in self.graph.stream(
            payload, config=self.config, stream_mode=['messages', 'updates', 'custom']
        ):
            if self._stopped:
                usage = self._usage_event()
                if usage:
                    yield usage
                yield {'type': 'paused', 'reason': 'stopped'}
                return
            if mode == 'custom':
                if isinstance(chunk, dict) and chunk.get('type'):
                    yield chunk
                continue
            if mode == 'messages':
                token, _meta = chunk
                # The `messages` stream also yields each ToolMessage. Its content is the tool's
                # answer, which `updates` already projects as a `tool_result` block; emitting it
                # here as assistant text printed the same JSON twice — once in the card, once as
                # a raw paragraph under it.
                if isinstance(token, ToolMessage):
                    continue
                self._collect_usage(token)
                finish = str((getattr(token, 'response_metadata', None) or {}).get('finish_reason') or '')
                if finish:
                    self._finish_reason = finish
                # The chain of thought rides the chunk's extra kwargs, not its content: `ChatOpenAI`
                # drops a gateway's `reasoning_content` unless the transport rescues it, and
                # `ChatOllama` puts its `thinking` field there by design.
                extra = getattr(token, 'additional_kwargs', None) or {}
                reasoning = extra.get('reasoning_content') or extra.get('reasoning') or ''
                if isinstance(reasoning, list):
                    reasoning = ''.join(str(part.get('text') or '') for part in reasoning if isinstance(part, dict))
                if reasoning:
                    yield {'type': 'thinking', 'text': str(reasoning)}
                for kind, text in _blocks(getattr(token, 'content', '')):
                    yield {'type': kind, 'text': text}
                yield from self._tool_drafts(token, drafts)
                continue
            if mode != 'updates' or not isinstance(chunk, dict):
                continue
            for event in self._updates(chunk, seen_calls):
                if event.get('type') == 'tool_start':
                    # The call is complete: a later call reuses the same index, and it must be
                    # announced as its own draft instead of inheriting this one.
                    self._forget_drafts(drafts, str(event.get('tool') or ''))
                if event.get('type') == 'paused':
                    paused = True
                yield event
        usage = self._usage_event()
        if usage:
            yield usage
        if not paused:
            # `length` is the provider's word for a response cut by max_tokens; the panel must be
            # able to say "truncated" instead of presenting the cut text as a complete answer.
            reason = {'length': 'max_tokens', 'max_tokens': 'max_tokens', 'tool_calls': 'tool_use'}.get(
                self._finish_reason, self._finish_reason or 'stop'
            )
            yield {'type': 'done', 'stop_reason': reason}

    def _tool_drafts(self, token, drafts: dict[int, dict]):
        """Name the tool call the model is still writing, before its full arguments arrive.

        A provider streams a tool call as a name plus argument fragments; without this the panel
        showed a generic answer for the whole time a long question card or workflow draft was being
        composed. One event per call, and one more when ``present_artifact``'s kind becomes
        readable. The arguments themselves are never put on the wire.
        """
        for piece in getattr(token, 'tool_call_chunks', None) or []:
            if not isinstance(piece, dict):
                continue
            index = int(piece.get('index') or 0)
            state = drafts.setdefault(index, {'name': '', 'args': '', 'kind': '', 'announced': False})
            if piece.get('name'):
                state['name'] = str(piece['name'])
            # Only the head is ever read (the kind regex below), so a long workflow payload is not
            # kept in memory just to name the job.
            state['args'] = (state['args'] + str(piece.get('args') or ''))[:2048]
            name = state['name']
            if not name:
                continue
            if not state['announced']:
                state['announced'] = True
                yield {'type': 'tool_draft', 'tool': name}
            if name != 'present_artifact':
                continue
            # The kind is the one field the panel needs to name the job; it is read from the head
            # of the arguments so a nested "kind" inside the payload cannot be mistaken for it.
            match = re.search(r'"kind"\s*:\s*"([A-Za-z0-9_]+)"', state['args'])
            if match and match.group(1) != state['kind']:
                state['kind'] = match.group(1)
                yield {'type': 'tool_draft', 'tool': name, 'kind': state['kind']}

    def _forget_drafts(self, drafts: dict[int, dict], tool: str) -> None:
        for index in [key for key, state in drafts.items() if state['name'] == tool]:
            drafts.pop(index, None)

    def _collect_usage(self, token) -> None:
        """Read the provider's token counts off a chunk, one slot per model call."""
        meta = getattr(token, 'usage_metadata', None) or {}
        response = getattr(token, 'response_metadata', None) or {}
        usage = response.get('token_usage') or response.get('usage') or response.get('usage_metadata') or {}
        prompt = int(meta.get('input_tokens') or usage.get('prompt_tokens') or usage.get('input_tokens') or 0)
        completion = int(meta.get('output_tokens') or usage.get('completion_tokens') or usage.get('output_tokens') or 0)
        cached = int(
            (meta.get('input_token_details') or {}).get('cache_read')
            or usage.get('cached_tokens')
            or usage.get('cache_read_input_tokens')
            or 0
        )
        reasoning = int((meta.get('output_token_details') or {}).get('reasoning') or usage.get('reasoning_tokens') or 0)
        # A chunk with no id shares the fallback slot; providers that stream anonymous chunks keep
        # the old "largest cumulative total" behaviour instead of inventing a sum.
        slot = self._usage_calls.setdefault(
            str(getattr(token, 'id', '') or '') or 'call',
            {'prompt': 0, 'completion': 0, 'cached': 0, 'reasoning': 0},
        )
        for key, value in (
            ('prompt', prompt),
            ('completion', completion),
            ('cached', cached),
            ('reasoning', reasoning),
        ):
            if value:
                slot[key] = max(slot[key], value)

    def _usage_event(self) -> dict | None:
        totals = {
            key: sum(slot[key] for slot in self._usage_calls.values())
            for key in ('prompt', 'completion', 'cached', 'reasoning')
        }
        self._usage = totals
        prompt = totals['prompt']
        completion = totals['completion']
        if not prompt and not completion:
            return None
        return {
            'type': 'usage',
            'usage': {
                'prompt_tokens': prompt,
                'completion_tokens': completion,
                'total_tokens': prompt + completion,
                'cached_tokens': self._usage['cached'],
                'reasoning_tokens': self._usage['reasoning'],
                'context_window': self.context_window,
            },
        }

    def _updates(self, chunk: dict, seen_calls: set[str]):
        interrupts = chunk.get('__interrupt__')
        if interrupts:
            yield from self._interrupts(interrupts)
        for node, update in chunk.items():
            if node == '__interrupt__' or not isinstance(update, dict):
                continue
            for message in update.get('messages') or []:
                for call in getattr(message, 'tool_calls', None) or []:
                    call_id = str(call.get('id') or '')
                    if not call_id or call_id in seen_calls:
                        continue
                    seen_calls.add(call_id)
                    name = str(call.get('name') or '')
                    if name in ('ask_user_question', 'request_approval'):
                        self._control_calls[name] = call_id
                    yield {
                        'type': 'tool_start',
                        'call_id': call_id,
                        'tool': name,
                        'arguments': call.get('args') or {},
                    }
                if isinstance(message, ToolMessage):
                    control = self._control_event(message)
                    if control is not None:
                        yield control
                        continue
                    ok = str(getattr(message, 'status', 'success')) != 'error'
                    content = getattr(message, 'content', '')
                    if (
                        self.max_tool_result_chars
                        and isinstance(content, str)
                        and len(content) > self.max_tool_result_chars
                    ):
                        content = content[: self.max_tool_result_chars] + '\n…（结果已截断）'
                    yield {
                        'type': 'tool_result',
                        'call_id': str(getattr(message, 'tool_call_id', '') or ''),
                        'tool': str(getattr(message, 'name', '') or ''),
                        'ok': ok,
                        'content': content,
                    }

    @staticmethod
    def _control_event(message):
        """A plan or an artifact is a card, not a tool result: the panel renders it differently."""
        name = str(getattr(message, 'name', '') or '')
        if name not in ('update_plan', 'present_artifact'):
            return None
        content = getattr(message, 'content', '')
        if isinstance(content, list):
            content = ''.join(str(block.get('text') or '') for block in content if isinstance(block, dict))
        try:
            payload = json.loads(str(content))
        except (TypeError, ValueError):
            return None
        if not isinstance(payload, dict):
            return None
        if name == 'update_plan' and isinstance(payload.get('steps'), list):
            return {'type': 'plan', 'steps': payload['steps']}
        if name == 'present_artifact' and isinstance(payload.get('artifact'), dict):
            return {'type': 'artifact', 'artifact': payload['artifact']}
        return None

    def _restore_pending(self) -> None:
        """Rebuild the pending map from the checkpoint (a new process, or a reloaded runner)."""
        state = self.graph.get_state(self.config)
        for item in getattr(state, 'interrupts', ()) or ():
            self._register(getattr(item, 'value', None))

    def _register(self, value) -> list[dict]:
        """Register one interrupt's calls and return the events that describe it."""
        if not isinstance(value, dict):
            value = {'question': str(value)}
        actions = value.get('action_requests') if isinstance(value.get('action_requests'), list) else []
        if actions:
            group = []
            questions = []
            for index, action in enumerate(actions):
                call_id = str(action.get('id') or f'{self.thread_id}-{index}')
                group.append(call_id)
                questions.append(
                    {
                        'id': call_id,
                        'header': str(action.get('name') or ''),
                        'question': f'是否执行 {action.get("name") or "这个操作"}？',
                        'options': [
                            {'label': '批准', 'value': 'approve'},
                            {'label': '拒绝', 'value': 'reject'},
                        ],
                        'allow_custom': False,
                        'detail': json.dumps(action.get('args') or {}, ensure_ascii=False),
                    }
                )
            for call_id in group:
                self._pending[call_id] = {'kind': 'approval', 'count': len(actions), 'group': group}
            return [
                {
                    'type': 'question',
                    'call_id': questions[0]['id'],
                    'questions': questions,
                    'tool_call_id': self._control_calls.get('request_approval', ''),
                },
                {'type': 'paused', 'reason': 'approval'},
            ]
        call_id = str(value.get('call_id') or '')
        self._pending[call_id] = {'kind': 'question', 'count': 1}
        questions = value.get('questions')
        if not isinstance(questions, list):
            questions = [
                {
                    'id': call_id,
                    'header': str(value.get('header') or ''),
                    'question': str(value.get('question') or ''),
                    'options': list(value.get('options') or []),
                    'allow_custom': bool(value.get('allow_custom', True)),
                    'detail': str(value.get('detail') or ''),
                }
            ]
        return [
            {
                'type': 'question',
                'call_id': call_id,
                'questions': questions,
                'tool_call_id': self._control_calls.get('ask_user_question', ''),
            },
            {'type': 'paused', 'reason': 'question'},
        ]

    def _interrupts(self, interrupts):
        for item in interrupts:
            yield from self._register(getattr(item, 'value', None))
