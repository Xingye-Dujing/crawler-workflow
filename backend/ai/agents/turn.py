"""One external-agent turn: start the CLI, create a session, prompt it, project its stream.

The panel's vocabulary is the product's, not ACP's: ``text``, ``thinking``, ``tool_start``,
``tool_result``, ``plan``, ``usage``, ``artifact``. Mapping once, here, means the runtime a user
picked cannot change what the transcript looks like.

Scope is enforced twice on purpose: the runtime's own startup flags (where it has them) and this
turn's answer to every ``session/request_permission``. A permission request that arrives before the
flag has taken effect still cannot exceed the owner's choice.
"""

from __future__ import annotations

import os
import threading
import time

from ai.agents import artifacts, consent, registry
from ai.agents.acp import AcpConnection, AcpError
from ai.errors import AIError

PROTOCOL_VERSION = 1

#: Read-only kinds. ``think`` is internal reasoning and never touches a file.
READ_KINDS = frozenset({'read', 'search', 'think'})

#: Kinds that change the project. Allowed in ``project`` only when every location is inside it.
WRITE_KINDS = frozenset({'edit', 'delete', 'move'})

#: How long a cancelled prompt gets to confirm before the child is closed instead.
CANCEL_GRACE = 15.0

#: A model list costs one ACP session; two tabs asking at once must not race two CLI processes.
MODELS_TTL = 300.0
_MODELS_CACHE: dict[tuple, tuple[float, dict]] = {}
_MODELS_LOCK = threading.Lock()


def _inside(path: str, root: str) -> bool:
    if not path or not root:
        return False
    try:
        candidate = os.path.normcase(os.path.abspath(os.path.expanduser(str(path))))
        base = os.path.normcase(os.path.abspath(str(root)))
    except (OSError, ValueError):
        return False
    return candidate == base or candidate.startswith(base + os.sep)


def allowed(scope: str, tool_call: dict, cwd: str) -> bool:
    """Whether the owner's scope permits this tool call."""
    scope = str(scope or 'read')
    if scope == 'full':
        return True
    kind = str((tool_call or {}).get('kind') or '').strip()
    if kind in READ_KINDS:
        return True
    if scope == 'project' and kind in WRITE_KINDS:
        locations = (tool_call or {}).get('locations') or []
        return bool(locations) and all(_inside(str((row or {}).get('path') or ''), cwd) for row in locations)
    return False


def pick_option(options: list, permit: bool) -> str:
    """The option id to answer with: an allow is preferred once, a reject is preferred once."""
    rows = [row for row in (options or []) if isinstance(row, dict)]
    wanted = 'allow' if permit else 'reject'
    ranked = sorted(
        rows,
        key=lambda row: (
            0 if str(row.get('kind') or '').startswith(wanted) else 1,
            0 if str(row.get('kind') or '').endswith('_once') else 1,
        ),
    )
    for row in ranked:
        if str(row.get('kind') or '').startswith(wanted) and row.get('optionId'):
            return str(row['optionId'])
    if len(rows) == 1 and rows[0].get('optionId'):
        # A single option is a yes/no the agent chose to express one way; refusing to answer would
        # hang the prompt with no way for the owner to decide.
        return str(rows[0]['optionId'])
    for row in rows:
        text = f'{row.get("kind") or ""} {row.get("optionId") or ""} {row.get("name") or ""}'.lower()
        if wanted in text:
            return str(row['optionId'])
    return ''


def _text_of(content) -> str:
    """A content block or list of blocks as plain text (a diff is named, not dumped)."""
    if isinstance(content, str):
        return content
    if isinstance(content, dict):
        kind = str(content.get('type') or '')
        if kind == 'text':
            return str(content.get('text') or '')
        if kind == 'content':
            return _text_of(content.get('content'))
        if kind == 'diff':
            return f'diff {content.get("path") or ""}'.strip()
        return ''
    if isinstance(content, list):
        return '\n'.join(part for part in (_text_of(item) for item in content) if part)
    return ''


def _content_text(content) -> str:
    """``ToolCallContent`` is a list of ``{type: content|diff|terminal, ...}`` wrappers."""
    parts = []
    for item in content or ():
        if not isinstance(item, dict):
            continue
        kind = str(item.get('type') or '')
        if kind == 'content':
            parts.append(_text_of(item.get('content')))
        elif kind == 'diff':
            parts.append(f'diff {item.get("path") or ""}'.strip())
    return '\n'.join(part for part in parts if part)[:4000]


def permission_handler(scope: str, cwd: str):
    """Answer the agent's permission request by the scope the owner picked before the turn."""

    def answer(method: str, params: dict) -> dict:
        if method != 'session/request_permission':
            raise AcpError('ai.runtimeUnsupported', kind='error', method=method)
        tool_call = params.get('toolCall') if isinstance(params.get('toolCall'), dict) else {}
        option_id = pick_option(params.get('options') or [], allowed(scope, tool_call, cwd))
        if not option_id:
            return {'outcome': {'outcome': 'cancelled'}}
        return {'outcome': {'outcome': 'selected', 'optionId': option_id}}

    return answer


class _Turn:
    """The mapping of one prompt's ACP updates into the panel's events."""

    def __init__(self, session_id: str):
        self.session_id = str(session_id or '')
        self.started: set[str] = set()
        self.titles: dict[str, str] = {}

    def map(self, update: dict) -> list:
        kind = str(update.get('sessionUpdate') or '')
        if kind in ('agent_message_chunk', 'agent_thought_chunk'):
            text = _text_of(update.get('content'))
            if not text:
                return []
            return [{'type': 'text' if kind == 'agent_message_chunk' else 'thinking', 'text': text}]
        if kind == 'tool_call':
            call_id = str(update.get('toolCallId') or '')
            title = str(update.get('title') or update.get('name') or '')
            self.started.add(call_id)
            self.titles[call_id] = title
            return [
                {
                    'type': 'tool_start',
                    'call_id': call_id,
                    'tool': str(update.get('name') or title or 'tool'),
                    'arguments': update.get('rawInput') if isinstance(update.get('rawInput'), dict) else {},
                }
            ]
        if kind == 'tool_call_update':
            call_id = str(update.get('toolCallId') or '')
            events: list[dict] = []
            if call_id and call_id not in self.started:
                # Some agents skip the first event; a result without a card is a card that opens
                # already finished, which is better than a result the panel cannot place.
                self.started.add(call_id)
                events.append(
                    {
                        'type': 'tool_start',
                        'call_id': call_id,
                        'tool': str(update.get('name') or update.get('title') or 'tool'),
                        'arguments': {},
                    }
                )
            status = str(update.get('status') or '')
            if status in ('completed', 'failed'):
                events.append(
                    {
                        'type': 'tool_result',
                        'call_id': call_id,
                        'tool': self.titles.get(call_id, ''),
                        'ok': status == 'completed',
                        'content': _content_text(update.get('content')),
                    }
                )
            elif status == 'in_progress':
                title = str(update.get('title') or '')
                if title:
                    self.titles[call_id] = title
                    events.append({'type': 'tool_progress', 'tool': call_id, 'stage': title[:80], 'note': ''})
            return events
        if kind == 'plan':
            steps = []
            for entry in update.get('entries') or ():
                if not isinstance(entry, dict):
                    continue
                content = str(entry.get('content') or '').strip()
                if content:
                    steps.append(content[:200])
            return [{'type': 'plan', 'steps': steps}] if steps else []
        return []


def _capabilities(conn: AcpConnection) -> dict:
    ready = conn.call(
        'initialize',
        {
            'protocolVersion': PROTOCOL_VERSION,
            'clientCapabilities': {
                'fs': {'readTextFile': False, 'writeTextFile': False},
                'terminal': False,
                'auth': {'terminal': False},
            },
            'clientInfo': {'name': 'caixihui', 'version': '1.0.0'},
        },
        timeout=30,
    )
    caps = ready.get('agentCapabilities')
    return caps if isinstance(caps, dict) else {}


def _open_session(conn: AcpConnection, *, cwd: str, mcp: list, session_id: str, caps: dict):
    """Reattach the conversation's saved session, or create one; ``(sessionId, configOptions)``."""
    if session_id and bool(caps.get('loadSession')):
        try:
            loaded = conn.call(
                'session/load',
                {'sessionId': session_id, 'cwd': cwd, 'mcpServers': list(mcp)},
                timeout=60,
            )
            options = loaded.get('configOptions')
            return str(loaded.get('sessionId') or session_id), options if isinstance(options, list) else []
        except AcpError:
            # A saved session can be gone (a cleaned state dir, another machine). Falling back to a
            # new session is honest because the transcript stays in this product.
            pass
    created = conn.call('session/new', {'cwd': cwd, 'mcpServers': list(mcp), 'additionalDirectories': []}, timeout=90)
    options = created.get('configOptions')
    return str(created.get('sessionId') or ''), options if isinstance(options, list) else []


def _set_model(conn: AcpConnection, session_id: str, options: list, model: str) -> None:
    """Ask for a model only when the runtime actually offers it; an unknown id is left alone."""
    if not model:
        return
    current = ''
    values = set()
    for option in options or ():
        if not isinstance(option, dict) or str(option.get('id') or '') != 'model':
            continue
        current = str(option.get('currentValue') or '')
        for row in option.get('options') or ():
            if isinstance(row, dict):
                values.add(str(row.get('value') or ''))
    if model == current or (values and model not in values):
        return
    conn.call('session/set_config_option', {'sessionId': session_id, 'configId': 'model', 'value': model}, timeout=30)


def _usage_event(usage: dict) -> dict | None:
    if not isinstance(usage, dict) or not usage:
        return None
    prompt_tokens = int(usage.get('inputTokens') or 0)
    completion = int(usage.get('outputTokens') or 0)
    return {
        'type': 'usage',
        'usage': {
            'prompt_tokens': prompt_tokens,
            'completion_tokens': completion,
            'total_tokens': int(usage.get('totalTokens') or prompt_tokens + completion),
            'cached_tokens': int(usage.get('cachedReadTokens') or 0),
            'reasoning_tokens': int(usage.get('thoughtTokens') or 0),
        },
    }


def run(
    *,
    spec,
    scope: str,
    cwd: str,
    prompt: list,
    model: str = '',
    session_id: str = '',
    mcp: list | None = None,
    turn_id: str = '',
    cancel=None,
    on_session=None,
    budget: float = 1800.0,
):
    """Yield the panel events of one external-agent turn.

    An exception (``AIError``) is the turn's failure: the runner turns it into the one error event,
    so a refusal is never mistaken for an empty answer.
    """
    cwd = os.path.abspath(str(cwd or '.'))
    argv = registry.argv(spec, scope)
    if not argv or not os.path.isfile(argv[0]):
        raise AIError('ai.runtimeMissing', kind='bad_request', runtime=spec.command, env=spec.env_bin)
    # The MCP surface reads this while the prompt streams: the owner's scope IS the consent for
    # write/execute tools, and a turn that ends stops being a permission.
    consent.arm(turn_id, scope)
    conn = AcpConnection(argv, cwd, spec.env(scope))
    conn.on_request = permission_handler(scope, cwd)
    try:
        conn.start()
        caps = _capabilities(conn)
        session_id, options = _open_session(conn, cwd=cwd, mcp=list(mcp or []), session_id=session_id, caps=caps)
        if not session_id:
            raise AcpError('ai.runtimeProtocol', kind='error', detail='session/new returned no sessionId')
        _set_model(conn, session_id, options, model)
        if on_session is not None:
            on_session(session_id)
        request_id = conn.send_request('session/prompt', {'sessionId': session_id, 'prompt': list(prompt)})
        state = _Turn(session_id)
        deadline = time.monotonic() + max(10.0, float(budget))
        cancelled_at = 0.0
        result: dict = {}
        while True:
            now = time.monotonic()
            if cancel is not None and cancel.is_set() and not cancelled_at:
                cancelled_at = now
                conn.notify('session/cancel', {'sessionId': session_id})
            if cancelled_at and now - cancelled_at > CANCEL_GRACE:
                break
            if not cancelled_at and now > deadline:
                raise AcpError('ai.runtimeTimeout', kind='network', detail=conn.stderr_tail(4))
            message = conn.next_message(min(1.0, max(0.05, deadline - now)))
            if message is None:
                continue
            if message.get('id') == request_id and ('result' in message or 'error' in message):
                result = AcpConnection.result_of(message)
                break
            params = message.get('params') if isinstance(message.get('params'), dict) else {}
            if str(message.get('method') or '') != 'session/update':
                continue
            update = params.get('update') if isinstance(params.get('update'), dict) else {}
            yield from state.map(update)
            yield from ({'type': 'artifact', 'artifact': offer} for offer in artifacts.drain(turn_id))
        usage = _usage_event(result.get('usage'))
        if usage:
            yield usage
        stop_reason = str(result.get('stopReason') or '')
        if stop_reason == 'refusal':
            raise AcpError('ai.runtimeRefused', kind='error', runtime=spec.id)
        if stop_reason == 'cancelled' and cancel is not None and not cancel.is_set():
            yield {'type': 'paused', 'reason': 'stopped'}
        yield from ({'type': 'artifact', 'artifact': offer} for offer in artifacts.drain(turn_id))
    finally:
        artifacts.forget(turn_id)
        consent.forget(turn_id)
        conn.close()


def models(*, spec, cwd: str, scope: str = 'read', timeout: float = 60.0, fresh: bool = False) -> dict:
    """Ask the runtime for its model list by opening one throwaway session and closing it.

    Cached and serialized per ``(runtime, cwd)``: the panel asks once per pick, two tabs ask the
    same question, and two concurrent ``opencode acp`` processes racing on their own state dir can
    both come back with an empty catalogue. One probe, shared answer. ``fresh`` is the panel's
    retry after it saw nothing.
    """
    cwd = os.path.abspath(str(cwd or '.'))
    key = (str(spec.id), cwd)
    now = time.monotonic()
    with _MODELS_LOCK:
        hit = _MODELS_CACHE.get(key)
        if hit is not None and not fresh and now - hit[0] < MODELS_TTL:
            return dict(hit[1])
        result = _probe_models(spec=spec, cwd=cwd, scope=scope, timeout=timeout)
        if result.get('models'):
            _MODELS_CACHE[key] = (time.monotonic(), dict(result))
        return result


def _probe_models(*, spec, cwd: str, scope: str, timeout: float) -> dict:
    argv = registry.argv(spec, scope)
    if not argv or not os.path.isfile(argv[0]):
        raise AIError('ai.runtimeMissing', kind='bad_request', runtime=spec.command, env=spec.env_bin)
    conn = AcpConnection(argv, cwd, spec.env(scope))
    try:
        conn.start()
        _capabilities(conn)
        created = conn.call('session/new', {'cwd': cwd, 'mcpServers': [], 'additionalDirectories': []}, timeout=timeout)
        rows = []
        current = ''
        for option in created.get('configOptions') or ():
            if not isinstance(option, dict) or str(option.get('id') or '') != 'model':
                continue
            current = str(option.get('currentValue') or '')
            for row in option.get('options') or ():
                if isinstance(row, dict) and row.get('value'):
                    rows.append({'id': str(row['value']), 'label': str(row.get('name') or row['value'])})
        return {'models': rows, 'current': current}
    finally:
        conn.close()
