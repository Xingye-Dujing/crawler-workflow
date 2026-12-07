"""Assemble a harness for one account: directory, provider, skills, checkpointer, graph.

Everything that depends on *where* and *which* lives here, so ``service.py`` can stay a pure
orchestrator. Two caches are deliberate:

* the graph is compiled once per (account, provider, model, key mark, policy). Compiling is cheap but
  a checkpointer opens a SQLite file, and one connection per request would leak handles under a
  chatty panel;
* skills are synced on every call but only rewritten when their bytes change, so the cache is a
  no-op after the first turn.

The factory takes the legacy workspace rather than building one: the store is still the old
engine's, and the caller already holds the account-scoped instance.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import sqlite3
import threading
from dataclasses import replace
from pathlib import Path

from ai import agents, skill_policy
from ai.errors import AIError
from ai.providers import registry
from langgraph.checkpoint.sqlite import SqliteSaver
from panel_host import access as panel_access
from runtime import paths
from surfaces.agent import internal_tools

from ai_host.harness import control, memory_files, plugins
from ai_host.harness import skills as skill_files
from ai_host.harness.errors import HarnessError
from ai_host.harness.graph import build as build_graph
from ai_host.harness.graph import build_runtime
from ai_host.harness.guidance import GuidanceMiddleware
from ai_host.harness.models import build as build_model
from ai_host.harness.policy import HarnessPolicy
from ai_host.harness.service import HarnessService
from ai_host.harness.tools import build_all
from ai_host.store import Store

_LOCK = threading.Lock()
_GRAPHS: dict[tuple, object] = {}
_CHECKPOINTERS: dict[str, object] = {}
_STORES: dict[str, object] = {}


def _data_dir(account: str) -> Path:
    return Path(paths.for_account(account).ai_db).parent


def data_dir_for(account: str) -> Path:
    return _data_dir(account)


def _root(account: str) -> Path:
    """The account's harness directory (skills, checkpoints). ``default`` is the local owner."""
    return _data_dir(account) / 'harness'


def store_for(account: str) -> Store:
    """The account's ``ai.db``, opened once. The path is the one the previous engine used, so an
    existing conversation is read by the new engine without a migration."""
    key = str(account or 'default')
    with _LOCK:
        store = _STORES.get(key)
        if store is None:
            path = _data_dir(key) / 'ai_workspace' / 'ai.db'
            path.parent.mkdir(parents=True, exist_ok=True)
            store = Store(str(path))
            _STORES[key] = store
        return store


def settle_interrupted_turns(account: str) -> int:
    """Boot recovery: a turn cannot outlive the process that streamed it.

    Opens the account's ``ai.db`` only when it already exists — a boot sweep must not create one
    for every account (the stores are lazy on purpose) — settles the orphaned turns and closes the
    handle again. Returns how many turns moved.
    """
    path = _data_dir(account) / 'ai_workspace' / 'ai.db'
    if not path.is_file():
        return 0
    store = Store(str(path))
    try:
        return store.settle_interrupted_turns()
    finally:
        store.close()


def _checkpointer(account: str):
    """One SQLite saver per account, shared by every turn of that account."""
    with _LOCK:
        saver = _CHECKPOINTERS.get(account)
        if saver is None:
            root = _root(account)
            root.mkdir(parents=True, exist_ok=True)
            connection = sqlite3.connect(str(root / 'checkpoints.sqlite'), check_same_thread=False)
            saver = SqliteSaver(connection)
            _CHECKPOINTERS[account] = saver
        return saver


def _provider(store, provider_id: str, account: str):
    """One provider: the product catalog's answer first, then a pack installed by this account.

    The fast path matters beyond speed: a built-in id must not touch the account store before the
    catalog has been asked, and a fake store in a unit test then stays a fake.
    """
    if str(provider_id or '') in registry.PROVIDERS:
        return registry.get_provider(provider_id)
    return plugins.provider_for(store, provider_id, account) or registry.get_provider(provider_id)


def _key_mark(api_key: str) -> str:
    """A stable, non-secret mark of the key a graph's model client was built with.

    The client bakes its key when the graph is compiled, so a graph built without one kept answering
    a provider 401 for every later resume and retry of that shape, even after the composer carried
    the key again (and a rotated key never took effect). The mark, not the key, keeps a cache key
    printable.
    """
    return hashlib.sha256(str(api_key or '').encode('utf-8')).hexdigest()[:16]


# ─── external agents ───


def runtime_root(account: str) -> str:
    """Where a runtime starts: the open project, else the account's own data folder.

    The project is the canonical state (a ``.cixi/`` folder the user may hand to someone else), so a
    delegated agent reads and writes the same files the canvas edits. A shell also starts here.
    """
    root = ''
    with contextlib.suppress(Exception):
        from services.projects.store import active_root

        root = str(active_root() or '')
    if root and os.path.isdir(root):
        return os.path.abspath(root)
    return os.path.abspath(str(paths.for_account(account).data_dir))


def _mcp_url() -> str:
    """The loopback MCP endpoint the external agent calls; no child Python, so packaging is safe."""
    port = int(str(os.environ.get('PORT') or '5000'))
    return f'http://127.0.0.1:{port}/api/mcp'


def _mcp_server(turn_id: str) -> dict:
    # The scope is NOT a header: it is armed in this process for the turn, so an agent cannot ask
    # for more than the owner chose, and a forged turn id finds nothing armed.
    headers = [{'name': 'X-Cixi-Turn', 'value': str(turn_id or '')}]
    token = str(os.environ.get('CIXI_MCP_TOKEN') or '')
    if token:
        headers.append({'name': 'Authorization', 'value': f'Bearer {token}'})
    return {'type': 'http', 'name': 'caixihui', 'url': _mcp_url(), 'headers': headers}


def _history(store, conversation_id: str, limit: int = 14, chars: int = 8000) -> str:
    """A compact transcript for a runtime that has no session of its own yet (a branch, a lost one).

    Only the previous turns: the current message is sent as the prompt. Capped, because a long
    conversation must not turn one prompt into a whole-context replay.
    """
    if not conversation_id:
        return ''
    from ai_host.store._compat import message_text

    rows = store.list_messages(conversation_id)[-limit:]
    lines: list[str] = []
    for row in rows:
        role = str(row.get('role') or '')
        if role not in ('user', 'assistant'):
            continue
        text = message_text(row).strip()
        if not text:
            continue
        lines.append(f'{"用户" if role == "user" else "助手"}：{text[:1200]}')
    if len(lines) <= 1:
        return ''
    body = '\n\n'.join(lines[:-1])
    return f'## 之前的对话（本次继续）\n\n{body[-chars:]}'


def _runtime_service(
    *,
    account: str,
    conversation_id: str,
    runtime: str,
    scope: str,
    model: str,
    title: str,
    agent_mode: str,
    bind_account=None,
    lang: str = '',
) -> HarnessService:
    """One external-agent turn: the same service, with a one-node graph instead of the deep agent."""
    from core.config import Config

    from i18n import t

    try:
        spec = agents.get(runtime)
    except AIError as exc:
        raise HarnessError(exc.localized(), kind='refused', key=exc.key, status=400) from exc
    if spec.local_only and Config.CLOUD_MODE:
        raise HarnessError(
            t('ai.runtimeCloud', runtime=spec.id),
            kind='refused',
            key='ai.runtimeCloud',
            status=403,
        )
    path = agents.registry.resolve(spec)
    if not path:
        raise HarnessError(
            t('ai.runtimeMissing', runtime=spec.command, env=spec.env_bin),
            kind='refused',
            key='ai.runtimeMissing',
            status=409,
        )
    store = store_for(account)
    key = str(account or 'default')
    scope = 'read' if agent_mode == 'plan' else (str(scope or 'read') if scope in agents.SCOPES else 'read')
    session_id = store.last_runtime_session(conversation_id, account, spec.id) if conversation_id else ''
    cancel_event = threading.Event()
    cwd = runtime_root(key)

    def events_for(content, turn_id, cancel):
        prompt = agents.prompt.blocks(content)
        if not prompt:
            raise AIError('ai.runtimeEmptyPrompt', kind='bad_request')
        if not session_id:
            history = _history(store, conversation_id)
            if history:
                prompt.insert(0, {'type': 'text', 'text': history + '\n\n---\n'})
        yield from agents.run(
            spec=spec,
            scope=scope,
            cwd=cwd,
            prompt=prompt,
            model=model,
            session_id=session_id,
            mcp=[_mcp_server(turn_id)],
            turn_id=turn_id,
            cancel=cancel,
            on_session=lambda sid: store.set_turn_runtime_session(turn_id, sid),
        )

    graph = build_runtime(
        events_for=events_for,
        cancel_event=cancel_event,
        checkpointer=_checkpointer(key),
    )
    return HarnessService(
        store,
        graph,
        account=account,
        conversation_id=conversation_id,
        provider=spec.id,
        model=model,
        title=title,
        agent_mode=agent_mode,
        bind_account=bind_account,
        lang=lang,
        cancel_event=cancel_event,
    )


def _graph(
    account: str,
    provider_id: str,
    model: str,
    model_factory,
    policy: HarnessPolicy,
    api_key: str = '',
    agent_mode: str = 'build',
):
    mode = 'plan' if str(agent_mode or '').strip().lower() == 'plan' else 'build'
    store = store_for(account)
    plugin_tools = plugins.tool_overlay(store, account)
    # A panel switched off withdraws its tools, skills and prompt paragraph; this is the one read
    # of that rule, and every fact below (and the cache key) follows it.
    off = panel_access.withdrawal(account)
    memories = store.list_memories(account)
    memory_digest = hashlib.sha256(memory_files.render(memories).encode('utf-8')).hexdigest()[:16]
    key = (
        account,
        provider_id,
        model,
        _key_mark(api_key),
        policy.temperature,
        policy.safety,
        policy.context_scope,
        policy.max_context_chars,
        policy.reasoning_effort,
        policy.thinking,
        memory_digest,
        mode,
        # An installed or disabled pack changes the tool list, so it must rebuild the graph; the
        # names are the signature, because a pack cannot change a tool's schema without a reinstall.
        tuple(sorted(plugin_tools)),
        # The same for a panel switched off: its tools and skills leave this account's turn, so the
        # graph compiled while they were offered is not this turn's graph.
        tuple(sorted(off['tools'])),
        tuple(sorted(off['skills'])),
        hashlib.sha256('\n'.join(off['paragraphs']).encode('utf-8')).hexdigest()[:16],
    )
    with _LOCK:
        graph = _GRAPHS.get(key)
        if graph is not None:
            return graph
    provider = _provider(store, provider_id, account)
    root = _root(account)
    declared = dict(skill_policy.all_skills())
    declared.update(plugins.skill_overlay(store, account))
    declared = {name: spec for name, spec in declared.items() if name not in off['skills']}
    skill_files.sync(root, declared)
    memory_path = memory_files.sync(root, memories)
    offered = {**internal_tools(), **plugin_tools}
    tools = build_all({name: spec for name, spec in offered.items() if name not in off['tools']})
    tools += control.control_tools()
    system_prompt = policy.system_prompt(skill_policy.GLOBAL_POLICY)
    for paragraph in off['paragraphs']:
        system_prompt += '\n\n' + paragraph
    if mode == 'plan':
        system_prompt += (
            '\n\n## 计划模式（只读）\n'
            '本轮只允许读：不要调用 permission 为 write:* 或 exec:* 的工具。'
            '需要改动时用 present_artifact 提出方案，让用户应用。'
        )
    graph = build_graph(
        model=model_factory(provider, model),
        tools=tools,
        system_prompt=system_prompt,
        workspace_dir=root,
        checkpointer=_checkpointer(account),
        interrupt_on={},
        use_skills=True,
        middleware=[GuidanceMiddleware()],
        memory=[memory_path] if memory_path else None,
        read_only=mode == 'plan',
    )
    with _LOCK:
        _GRAPHS[key] = graph
    return graph


def service(
    *,
    account: str,
    conversation_id: str = '',
    provider_id: str = '',
    model: str = '',
    runtime: str = '',
    scope: str = '',
    api_key: str = '',
    title: str = '',
    model_factory=None,
    thinking: bool | None = None,
    agent_mode: str = 'build',
    bind_account=None,
    lang: str = '',
) -> HarnessService:
    """One account's harness service, ready for a turn or an answer.

    ``thinking`` is the composer's 深度思考 switch, not a server setting: ``True`` asks the provider
    to reason first (the configured effort, at least ``medium``); ``False`` sends no reasoning field
    at all; ``None`` (a resume or a retry, which carry no switch) leaves the configured policy alone.
    A provider/model that does not declare ``thinking`` is refused BY NAME — a turn that quietly
    answered without it would claim a model behaviour it never had.

    ``runtime`` selects an external agent instead of a provider: the model, the tools and the loop
    belong to that CLI, and only the surface (events, transcript, artifacts) stays this product's.
    """
    if runtime:
        return _runtime_service(
            account=account,
            conversation_id=conversation_id,
            runtime=runtime,
            scope=scope,
            model=model,
            title=title,
            agent_mode=agent_mode,
            bind_account=bind_account,
            lang=lang,
        )
    policy = HarnessPolicy.load()
    if thinking is True:
        if provider_id:
            provider = _provider(store_for(account), provider_id, str(account or 'default'))
            if not provider.spec.supports('thinking', model):
                from i18n import t

                where = f'{provider_id}/{model or "default"}'
                raise HarnessError(
                    t('ai.thinkingUnsupported', detail=where),
                    kind='refused',
                    key='ai.thinkingUnsupported',
                    detail=where,
                )
        policy = replace(policy, reasoning_effort=policy.reasoning_effort or 'medium', thinking=True)
    elif thinking is False:
        # The switch is off: answer directly, even though a previous turn left an effort configured.
        policy = replace(policy, reasoning_effort='', thinking=False)
    factory = model_factory or (
        lambda provider, name: build_model(
            provider,
            name,
            api_key,
            temperature=policy.temperature,
            timeout=policy.timeout,
            reasoning_effort=policy.reasoning_effort,
            thinking=policy.thinking,
        )
    )
    graph = _graph(
        str(account or 'default'),
        str(provider_id or ''),
        str(model or ''),
        factory,
        policy,
        api_key,
        agent_mode=agent_mode,
    )
    context_window = 0
    if provider_id:
        with contextlib.suppress(Exception):
            context_window = _provider(store_for(account), provider_id, str(account or 'default')).context_window(model)
    return HarnessService(
        store_for(str(account or 'default')),
        graph,
        account=account,
        conversation_id=conversation_id,
        provider=provider_id,
        model=model,
        title=title,
        max_tool_result_chars=policy.max_tool_result_chars,
        context_window=context_window,
        agent_mode=agent_mode,
        bind_account=bind_account,
        lang=lang,
    )


def reset() -> None:
    """Drop the compiled graphs and savers (tests, and an account switching provider mid-session)."""
    with _LOCK:
        _GRAPHS.clear()
        _CHECKPOINTERS.clear()
        _STORES.clear()
