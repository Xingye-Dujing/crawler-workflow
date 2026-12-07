"""The workspace-shaped door to the new engine.

`api/ai_workspace.py` calls a workspace: ``ask(request)``, ``answer(...)``, ``stop(...)`` and a long
list of reads. Swapping the engine should replace those three verbs and nothing else, so this class
implements them with the harness and forwards every other attribute to the legacy workspace.

That is also why the switch lives in ``WorkspaceManager.workspace``: the routes keep calling the
same object and never learn which engine answered. A rollback is one environment variable, not a
deploy.
"""

from __future__ import annotations

import threading
import weakref

from ai.agents.registry import RUNTIMES as _RUNTIMES

from ai_host.harness.errors import HarnessError
from ai_host.harness.reads import WorkspaceReads

#: What ``web_search: true`` adds to the turn: the harness has one web capability (the two tools),
#: so the switch steers THIS turn to use it instead of being a provider field nobody reads.
WEB_SEARCH_DIRECTIVE = (
    '本轮用户开启了联网搜索：答案依赖最新或站外信息时，先调用 web_search 查证，必要时用 fetch_url 读原文；'
    '引用网页时给出链接，并把“页面说的”与“我的推断”分开。'
)

#: The runner behind each conversation streaming in THIS process, together with the account that
#: opened it.
#:
#: One request opens the turn and a later one stops or reattaches to it, and every route asks the
#: manager for a fresh facade — an instance attribute is empty in exactly the request that needs it,
#: so 停止 answered "nothing to stop" and a reattach could not tell a live turn from one whose
#: process died. Weak values keep the registry honest: the entry goes away with the streaming
#: request that owns the runner, which is the moment the turn stops being driven. The account is
#: part of the entry because a conversation id is an addressing key, not an authorization: a second
#: account on the same host must not be able to stop, steer or reattach another account's turn.
#: A plain dict of ``(owner, weakref)`` rather than a ``WeakValueDictionary``: the entry must carry
#: the account, and a tuple cannot be weakly referenced. The weakref is taken explicitly, so the
#: service still goes away with the streaming request that owns it; ``_tracked`` prunes a dead one.
_ACTIVE: dict[str, tuple[str, weakref.ReferenceType]] = {}
_ACTIVE_LOCK = threading.RLock()

#: The external agents a conversation may run on (``ai/agents/registry.py`` is the declaration).
_RUNTIME_IDS = frozenset(_RUNTIMES)


def _runtime_options(row: dict) -> dict:
    """``{runtime, scope}`` for a conversation whose provider column names an external agent."""
    provider = str((row or {}).get('provider') or '')
    if provider not in _RUNTIME_IDS:
        return {}
    return {'runtime': provider, 'scope': str((row or {}).get('scope') or '')}


def _track(conversation_id: str, service, account: str = '') -> None:
    """Remember the live service for one conversation; ``account`` empty is a test-only wildcard."""
    key = str(conversation_id or '')

    def _gone(reference) -> None:
        # A dead service takes its entry with it, exactly as the WeakValueDictionary did before the
        # owner joined the entry; the identity guard keeps a newer service under the same key.
        with _ACTIVE_LOCK:
            current = _ACTIVE.get(key)
            if current is not None and current[1] is reference:
                _ACTIVE.pop(key, None)

    with _ACTIVE_LOCK:
        try:
            reference = weakref.ref(service, _gone)
        except TypeError:
            # A non-weak-referenceable stand-in (a test double): keep it alive for the test.
            _ACTIVE[key] = (str(account or ''), lambda: service)
            return
        _ACTIVE[key] = (str(account or ''), reference)


def _tracked(account: str, conversation_id: str):
    """The live service only when *account* opened it (an empty owner is the test wildcard)."""
    key = str(conversation_id or '')
    with _ACTIVE_LOCK:
        entry = _ACTIVE.get(key)
        if entry is None:
            return None
        owner, reference = entry
        service = reference()
        if service is None:
            _ACTIVE.pop(key, None)
            return None
        if owner and account and owner != account:
            return None
        return service


def _answer_value(answers, custom: str, call_id: str):
    """The panel's answer payload as the value one card expects.

    The card sends a map keyed by call id (plus optional free text); an approval may arrive as
    ``{'approved': True}``. Both shapes are folded here so the runner only ever sees one value.
    """
    if isinstance(answers, dict):
        value = answers.get(call_id)
        if isinstance(value, dict) and 'approved' in value:
            return 'approve' if value.get('approved') else 'reject'
        if value is not None:
            return value
        if isinstance(answers.get('approved'), bool):
            return 'approve' if answers['approved'] else 'reject'
        if custom:
            return custom
        return answers
    return answers if answers is not None else custom


class HarnessWorkspace(WorkspaceReads):
    """One account's harness behind the legacy workspace's three turn verbs."""

    def __init__(self, host, account: str, service_factory=None, store=None, workspace_base=None):
        super().__init__(host, account, service_factory=service_factory, store=store, workspace_base=workspace_base)

    @property
    def host(self):
        return self._host

    @property
    def store(self):
        """The product's store, never the legacy one: routes read ``workspace.store`` directly."""
        return self._store_for_reads()

    def _service(self, **kwargs):
        if self._factory is not None:
            return self._factory(account=self._account, **kwargs)
        from ai_host.harness.factory import service
        from i18n import get_lang

        return service(
            account=self._account,
            bind_account=getattr(self._host, 'bind_account', None),
            lang=get_lang(),
            **kwargs,
        )

    def _pinned_skills(self, ids) -> list[tuple[str, str]]:
        """The skills this turn pins, as ``(id, body)`` in the order the panel listed them.

        Deep Agents discovers skills from disk and lets the model choose; an explicit selection is a
        product promise that the body is in THIS turn without the model having to load it. An unknown
        id is refused by name, never silently dropped.
        """
        wanted = [str(item).strip() for item in (ids or []) if str(item).strip()]
        if not wanted:
            return []
        from ai import skill_policy
        from panel_host import access as panel_access

        from ai_host.harness import plugins

        declared = dict(skill_policy.all_skills())
        declared.update(plugins.skill_overlay(self._store_for_reads(), self._account))
        # A switched-off panel withdraws its skill from this account's turn, exactly as the list
        # stops offering it; a stale picker cannot pin what is off.
        off = panel_access.disabled_skills(self._account)
        declared = {name: spec for name, spec in declared.items() if name not in off}
        pinned = []
        for skill_id in wanted:
            spec = declared.get(skill_id)
            if spec is None:
                raise HarnessError(f'unknown skill {skill_id!r}', key='skill.unknown', status=400)
            pinned.append((skill_id, str(getattr(spec, 'prompt', '') or '')))
        return pinned

    def _require_key(self, provider_id: str, api_key: str) -> None:
        """Refuse a turn whose provider needs a key before its response stream starts.

        A resume or a retry takes its provider from the conversation/turn row, so the composer's own
        pre-check (which names the provider it selected) never covers it. The question card's answer
        used to travel without the key: the resumed turn started, the provider answered 401 under
        the stream, and the panel showed "凭据被拒绝" right after a card the user had just answered,
        while the very same key worked on the next message.
        """
        provider = self.provider_or_none(str(provider_id or ''))
        if provider is None or not getattr(provider.spec, 'requires_key', False) or api_key:
            return
        from i18n import t

        raise HarnessError(t('ai.keyMissing'), kind='refused', key='ai.keyMissing')

    def _refuse_cooling(self, provider_id: str) -> None:
        """A provider that failed repeatedly answers one sentence instead of another failed turn.

        The transport already retries inside one request; this is the state across turns, so the
        reader is not made to discover the same outage once per message.
        """
        from ai.providers import circuit

        from i18n import t

        left = circuit.remaining(circuit.scope(self._account, str(provider_id or '')))
        if left <= 0:
            return
        seconds = int(left) + (1 if left % 1 else 0)
        raise HarnessError(
            t('ai.providerCoolingDown', seconds=seconds),
            kind='refused',
            key='ai.providerCoolingDown',
            status=429,
            detail=seconds,
        )

    def ask(self, request):
        payload = getattr(request, 'context_payload', None) or {}
        runtime = str(getattr(request, 'runtime', '') or '')
        provider_id = str(getattr(request, 'provider', '') or '')
        # A stale page (or a conversation deleted in another window) must not send its next turn
        # under an id no row holds: the store has no foreign key, so the turn would be written to a
        # conversation nobody can open. A blank id is the normal "create one" path.
        conversation_id = str(getattr(request, 'conversation_id', '') or '')
        if conversation_id and not self._store_for_reads().get_conversation(conversation_id, self._account):
            from i18n import t

            raise HarnessError(
                t('conversation.unknown'), kind='not_found', key='conversation.unknown', detail=conversation_id
            )
        if not runtime:
            self._require_key(provider_id, str(getattr(request, 'api_key', '') or ''))
            self._refuse_cooling(provider_id)
        mode = str(getattr(request, 'agent_mode', '') or 'build').strip().lower()
        if mode not in ('build', 'plan'):
            from i18n import t

            raise HarnessError(
                t('ai.agentModeUnsupported', detail=mode),
                kind='refused',
                key='ai.agentModeUnsupported',
                detail=mode,
            )
        # A native skill is this product's teaching text for ITS model; the runtime has its own
        # skills and its own prompt, so pinning one here would inject a second opinion.
        pinned = [] if runtime else self._pinned_skills(getattr(request, 'skills', None))
        options = {
            'conversation_id': str(getattr(request, 'conversation_id', '') or ''),
            'provider_id': '' if runtime else str(getattr(request, 'provider', '') or ''),
            'model': str(getattr(request, 'model', '') or ''),
            'api_key': str(getattr(request, 'api_key', '') or ''),
            'thinking': bool(getattr(request, 'thinking', False)),
            'agent_mode': mode,
        }
        if runtime:
            options['runtime'] = runtime
            options['scope'] = str(getattr(request, 'scope', '') or '')
        service = self._service(**options)
        text = str(getattr(request, 'text', '') or '')
        if not runtime and bool(getattr(request, 'web_search', False)):
            text = f'{WEB_SEARCH_DIRECTIVE}\n\n---\n\n{text}'
        block = self._reference_block(payload.get('references'))
        if block:
            text = f'本轮引用（用户用 @ 指定）：\n\n{block}\n\n---\n\n{text}'
        selection = str(payload.get('selection') or '').strip()
        if selection:
            if len(selection) > 4000:
                selection = selection[:4000] + '\n…（选中内容已截断）'
            text = f'本轮用户选中的原文（只针对这段回答/引用）：\n\n{selection}\n\n---\n\n{text}'
        attachments = payload.get('attachments') or []
        events = service.turn(
            text,
            attachments,
            pinned=pinned,
            tool_context=self._tool_context(request, payload),
            project=self._project_root(),
        )
        if runtime:
            # The picker's choice is the conversation's, so reopening it restores the same brain.
            self._store_for_reads().set_conversation_runtime(
                service.conversation_id, self._account, runtime, options.get('scope') or ''
            )
        _track(service.conversation_id, service, self._account)
        return events

    def _reference_block(self, rows) -> str:
        """The user's ``@`` references as bounded text; a stale id is named, never dropped silently."""
        from ai import reference_text

        parts = []
        used = 0
        for row in rows or []:
            kind = str((row or {}).get('kind') or '')
            identifier = str((row or {}).get('id') or '')
            if not kind or not identifier:
                continue
            text = str(self._host.resolve_reference(kind, identifier) or '').strip()
            if not text:
                parts.append(f'（引用 {kind}:{identifier} 已不可读，已跳过）')
                continue
            room = reference_text.TURN_CHARS - used
            if room <= 0:
                parts.append(f'（其余引用超出本轮 {reference_text.TURN_CHARS} 字符预算，已省略）')
                break
            parts.append(text[:room])
            used += len(text[:room])
        return '\n\n'.join(parts)

    def _tool_context(self, request, payload: dict) -> dict:
        """What a tool may read as this turn's fallback: identity plus the composer's own context."""
        context = {
            'account': self._account,
            'provider': str(getattr(request, 'provider', '') or ''),
            'model': str(getattr(request, 'model', '') or ''),
            'api_key': str(getattr(request, 'api_key', '') or ''),
        }
        for key in ('dataset_id', 'run_id'):
            if payload.get(key):
                context[key] = str(payload[key])
        return context

    def branch(self, conversation_id, message_id, account: str = ''):
        """Copy the transcript before a message into a new conversation; the source is untouched."""
        store = self._store_for_reads()
        row = store.get_conversation(str(conversation_id or ''), account or self._account)
        if not row:
            from i18n import t

            raise HarnessError(t('ai.branchUnknown'), key='ai.branchUnknown', status=404)
        service = self._service(
            conversation_id=str(conversation_id or ''),
            provider_id='' if str(row.get('provider') or '') in _RUNTIME_IDS else str(row.get('provider') or ''),
            model=str(row.get('model') or ''),
            **_runtime_options(row),
        )
        return service.branch(str(message_id or ''))

    def answer(self, conversation_id, call_id, answers, *, custom: str = '', api_key: str = '', **_kwargs):
        row = self._store_for_reads().get_conversation(str(conversation_id or ''), self._account) or {}
        if not row:
            # A card from another window, a deleted chat, or a foreign id: the answer has no turn
            # to resume. Building a service for it used to raise inside the provider registry and
            # surface as a 500 instead of the named stale/404.
            from i18n import t

            raise HarnessError(t('conversation.unknown'), kind='not_found', key='conversation.unknown', status=404)
        provider_id = str(row.get('provider') or '')
        runtime = provider_id if provider_id in _RUNTIME_IDS else ''
        if not runtime:
            self._require_key(provider_id, str(api_key or ''))
            self._refuse_cooling(provider_id)
        service = self._service(
            conversation_id=str(conversation_id or ''),
            provider_id='' if runtime else str(row.get('provider') or ''),
            model=str(row.get('model') or ''),
            api_key=str(api_key or ''),
            agent_mode=str(row.get('mode') or 'build'),
            **_runtime_options(row),
        )
        value = _answer_value(answers, str(custom or ''), str(call_id or ''))
        events = service.answer(str(call_id or ''), value)
        _track(service.conversation_id, service, self._account)
        return events

    def usage(self, conversation_id: str) -> dict:
        """Token totals for one conversation, aggregated from the store's usage rows.

        The price table belonged to the old provider catalog; until the product's prices are wired
        here, ``cost`` is ``None`` and ``cost_complete`` is false — the panel shows tokens, not a
        made-up amount.
        """
        lines: dict[tuple[str, str], dict] = {}
        totals = {'prompt': 0, 'completion': 0, 'cached': 0, 'reasoning': 0, 'calls': 0}
        for row in self._store_for_reads().conversation_usage(conversation_id):
            provider = str(row.get('provider') or '')
            model = str(row.get('model') or '')
            line = lines.setdefault(
                (provider, model),
                {
                    'provider': provider,
                    'model': model,
                    'prompt_tokens': 0,
                    'completion_tokens': 0,
                    'cached_tokens': 0,
                    'calls': 0,
                },
            )
            for key, target in (
                ('prompt_tokens', 'prompt'),
                ('completion_tokens', 'completion'),
                ('cached_tokens', 'cached'),
            ):
                value = int(row.get(key) or 0)
                line[key] += value
                totals[target] += value
            totals['reasoning'] += int(row.get('reasoning_tokens') or 0)
            line['calls'] += int(row.get('calls') or 0)
            totals['calls'] += int(row.get('calls') or 0)
        return {
            'prompt_tokens': totals['prompt'],
            'completion_tokens': totals['completion'],
            'cached_tokens': totals['cached'],
            'reasoning_tokens': totals['reasoning'],
            'total_tokens': totals['prompt'] + totals['completion'],
            'cache_hit_rate': round(totals['cached'] / totals['prompt'], 4) if totals['prompt'] else 0.0,
            'calls': totals['calls'],
            'cost': None,
            'currency': '',
            'cost_complete': False,
            'models': list(lines.values()),
        }

    def subscribe(self, turn_id: str, after: int = 0):
        """Replay a turn's durable log from ``after`` through the live service that drives it."""
        store = self._store_for_reads()
        turn = store.get_turn(turn_id)
        service = _tracked(self._account, str(turn.get('conversation_id') or '')) if turn else None
        if service is not None and hasattr(service, 'subscribe'):
            return service.subscribe(turn_id, after)
        from ai_host.harness.service import read_turn_events

        return read_turn_events(store, turn_id, after)

    def retry(self, conversation_id: str, account: str = 'default', api_key: str = ''):
        """Re-run the last user text with the provider/model that turn used."""
        from ai_host.store._compat import message_text

        store = self._store_for_reads()
        owner = account or self._account
        conversation = store.get_conversation(str(conversation_id or ''), owner) or {}
        if not conversation:
            from i18n import t

            raise HarnessError(
                t('conversation.unknown'),
                kind='not_found',
                key='conversation.unknown',
                detail=str(conversation_id or ''),
            )
        last = store.last_message(conversation_id, 'user')
        if not last:

            def _empty():
                yield {'type': 'error', 'key': 'retry.noUserTurn', 'message': '没有可重跑的用户消息'}

            return _empty()
        origin = store.get_turn(str(last.get('turn_id') or ''), owner) or {}
        provider_id = str(origin.get('provider') or '')
        from ai.agents import RUNTIMES

        runtime = provider_id if provider_id in RUNTIMES else ''
        if not runtime:
            self._require_key(provider_id, str(api_key or ''))
            self._refuse_cooling(provider_id)
        options = {
            'conversation_id': conversation_id,
            'provider_id': '' if runtime else provider_id,
            'model': str(origin.get('model') or ''),
            'api_key': api_key,
            'agent_mode': str(conversation.get('mode') or 'build'),
        }
        if runtime:
            # A retry is a new turn on the same runtime: the CLI keeps its own session, and the
            # owner's scope is the one the conversation was last sent with.
            options['runtime'] = runtime
            options['scope'] = str(conversation.get('scope') or '')
        service = self._service(**options)
        events = service.retry_turn(message_text(last))
        _track(service.conversation_id, service, owner)
        return events

    def steer(self, conversation_id: str, text: str) -> bool:
        """Queue guidance for the live turn; the middleware applies it at the next model call.

        ``False`` means no runner is streaming in this process — a queued command nothing would read
        is exactly the silent failure this method used to refuse.
        """
        text = str(text or '').strip()
        if not text:
            return False
        if not self._store_for_reads().get_conversation(str(conversation_id or ''), self._account):
            return False
        service = _tracked(self._account, str(conversation_id or ''))
        runner = getattr(service, 'runner', None) if service is not None else None
        turn_id = str(getattr(runner, 'turn_id', '') or '')
        if not turn_id:
            return False
        self._store_for_reads().add_turn_command(turn_id, 'steer', {'text': text})
        return True

    def stop(self, conversation_id) -> bool:
        if not self._store_for_reads().get_conversation(str(conversation_id or ''), self._account):
            return False
        service = _tracked(self._account, str(conversation_id or ''))
        runner = getattr(service, 'runner', None) if service is not None else None
        if runner is None:
            return False
        runner.stop()
        return True

    def forget(self, conversation_id, account: str = '') -> None:
        """Drop the in-process turn bookkeeping for a conversation that no longer exists.

        The entry carries its owner; a caller that names another account's id must not remove the
        owner's live service from the registry.
        """
        owner = str(account or self._account)
        key = str(conversation_id or '')
        with _ACTIVE_LOCK:
            entry = _ACTIVE.get(key)
            if entry is None:
                return
            if entry[0] and entry[0] != owner:
                return
            _ACTIVE.pop(key, None)
