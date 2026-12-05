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
import sqlite3
import threading
from dataclasses import replace
from pathlib import Path

from ai import skills as product_skills
from ai.providers import registry
from langgraph.checkpoint.sqlite import SqliteSaver
from runtime import paths
from surfaces.agent import internal_tools

from ai_host.harness import control, memory_files, plugins
from ai_host.harness import skills as skill_files
from ai_host.harness.errors import HarnessError
from ai_host.harness.graph import build as build_graph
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
    )
    with _LOCK:
        graph = _GRAPHS.get(key)
        if graph is not None:
            return graph
    provider = _provider(store, provider_id, account)
    root = _root(account)
    declared = dict(product_skills.all_skills())
    declared.update(plugins.skill_overlay(store, account))
    skill_files.sync(root, declared)
    memory_path = memory_files.sync(root, memories)
    tools = build_all({**internal_tools(), **plugin_tools}) + control.control_tools()
    system_prompt = policy.system_prompt(product_skills.GLOBAL_POLICY)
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
    """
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
