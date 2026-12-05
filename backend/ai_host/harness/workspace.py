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

from ai_host.harness.errors import HarnessError
from ai_host.harness.reads import WorkspaceReads

#: What ``web_search: true`` adds to the turn: the harness has one web capability (the two tools),
#: so the switch steers THIS turn to use it instead of being a provider field nobody reads.
WEB_SEARCH_DIRECTIVE = (
    '本轮用户开启了联网搜索：答案依赖最新或站外信息时，先调用 web_search 查证，必要时用 fetch_url 读原文；'
    '引用网页时给出链接，并把“页面说的”与“我的推断”分开。'
)

#: The runner behind each conversation streaming in THIS process.
#:
#: One request opens the turn and a later one stops or reattaches to it, and every route asks the
#: manager for a fresh facade — an instance attribute is empty in exactly the request that needs it,
#: so 停止 answered "nothing to stop" and a reattach could not tell a live turn from one whose
#: process died. Weak values keep the registry honest: the entry goes away with the streaming
#: request that owns the runner, which is the moment the turn stops being driven.
_ACTIVE: weakref.WeakValueDictionary[str, object] = weakref.WeakValueDictionary()
_ACTIVE_LOCK = threading.RLock()


def _track(conversation_id: str, service) -> None:
    with _ACTIVE_LOCK:
        _ACTIVE[str(conversation_id or '')] = service


def _tracked(conversation_id: str):
    with _ACTIVE_LOCK:
        return _ACTIVE.get(str(conversation_id or ''))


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
        from ai import skills as product_skills

        from ai_host.harness import plugins

        declared = dict(product_skills.all_skills())
        declared.update(plugins.skill_overlay(self._store_for_reads(), self._account))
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

    def ask(self, request):
        payload = getattr(request, 'context_payload', None) or {}
        self._require_key(str(getattr(request, 'provider', '') or ''), str(getattr(request, 'api_key', '') or ''))
        mode = str(getattr(request, 'agent_mode', '') or 'build').strip().lower()
        if mode not in ('build', 'plan'):
            from i18n import t

            raise HarnessError(
                t('ai.agentModeUnsupported', detail=mode),
                kind='refused',
                key='ai.agentModeUnsupported',
                detail=mode,
            )
        pinned = self._pinned_skills(getattr(request, 'skills', None))
        service = self._service(
            conversation_id=str(getattr(request, 'conversation_id', '') or ''),
            provider_id=str(getattr(request, 'provider', '') or ''),
            model=str(getattr(request, 'model', '') or ''),
            api_key=str(getattr(request, 'api_key', '') or ''),
            thinking=bool(getattr(request, 'thinking', False)),
            agent_mode=mode,
        )
        text = str(getattr(request, 'text', '') or '')
        if bool(getattr(request, 'web_search', False)):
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
        _track(service.conversation_id, service)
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
            provider_id=str(row.get('provider') or ''),
            model=str(row.get('model') or ''),
        )
        return service.branch(str(message_id or ''))

    def answer(self, conversation_id, call_id, answers, *, custom: str = '', api_key: str = '', **_kwargs):
        row = self._store_for_reads().get_conversation(str(conversation_id or ''), self._account) or {}
        self._require_key(str(row.get('provider') or ''), str(api_key or ''))
        service = self._service(
            conversation_id=str(conversation_id or ''),
            provider_id=str(row.get('provider') or ''),
            model=str(row.get('model') or ''),
            api_key=str(api_key or ''),
            agent_mode=str(row.get('mode') or 'build'),
        )
        value = _answer_value(answers, str(custom or ''), str(call_id or ''))
        events = service.answer(str(call_id or ''), value)
        _track(service.conversation_id, service)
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
        service = _tracked(str(turn.get('conversation_id') or '')) if turn else None
        if service is not None and hasattr(service, 'subscribe'):
            return service.subscribe(turn_id, after)
        from ai_host.harness.service import read_turn_events

        return read_turn_events(store, turn_id, after)

    def retry(self, conversation_id: str, account: str = 'default', api_key: str = ''):
        """Re-run the last user text with the provider/model that turn used."""
        from ai_host.store._compat import message_text

        store = self._store_for_reads()
        last = store.last_message(conversation_id, 'user')
        if not last:

            def _empty():
                yield {'type': 'error', 'key': 'retry.noUserTurn', 'message': '没有可重跑的用户消息'}

            return _empty()
        origin = store.get_turn(str(last.get('turn_id') or ''), account or self._account) or {}
        self._require_key(str(origin.get('provider') or ''), str(api_key or ''))
        conversation = store.get_conversation(str(conversation_id or ''), account or self._account) or {}
        service = self._service(
            conversation_id=conversation_id,
            provider_id=str(origin.get('provider') or ''),
            model=str(origin.get('model') or ''),
            api_key=api_key,
            agent_mode=str(conversation.get('mode') or 'build'),
        )
        events = service.retry_turn(message_text(last))
        _track(service.conversation_id, service)
        return events

    def steer(self, conversation_id: str, text: str) -> bool:
        """Queue guidance for the live turn; the middleware applies it at the next model call.

        ``False`` means no runner is streaming in this process — a queued command nothing would read
        is exactly the silent failure this method used to refuse.
        """
        text = str(text or '').strip()
        if not text:
            return False
        service = _tracked(str(conversation_id or ''))
        runner = getattr(service, 'runner', None) if service is not None else None
        turn_id = str(getattr(runner, 'turn_id', '') or '')
        if not turn_id:
            return False
        self._store_for_reads().add_turn_command(turn_id, 'steer', {'text': text})
        return True

    def stop(self, conversation_id) -> bool:
        service = _tracked(str(conversation_id or ''))
        runner = getattr(service, 'runner', None) if service is not None else None
        if runner is None:
            return False
        runner.stop()
        return True
