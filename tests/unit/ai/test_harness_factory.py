"""The compiled graph carries a model client whose key was fixed when it was built.

A graph cached without a key answered a provider 401 on every later resume and retry of that shape,
even after the composer carried the key again — the panel showed "凭据被拒绝" while the same key
worked on the next message. The cache key therefore follows the key.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip('deepagents')
pytest.importorskip('langgraph')

pytestmark = pytest.mark.unit


def test_a_memory_reaches_the_memory_file_and_rebuilds_the_graph(tmp_path, monkeypatch):
    from ai_host.harness import factory

    factory.reset()
    monkeypatch.setattr(factory, '_data_dir', lambda account: tmp_path)
    store = factory.store_for('default')
    store.add_memory('default', '我偏好中文回答')

    built = []

    def fake_build_graph(*, memory=None, **_kwargs):
        built.append(memory)
        return object()

    monkeypatch.setattr(factory, '_provider', lambda store, provider_id, account: SimpleNamespace(spec=None))
    monkeypatch.setattr(factory, '_checkpointer', lambda account: None)
    monkeypatch.setattr(
        factory,
        'plugins',
        SimpleNamespace(tool_overlay=lambda store, account: {}, skill_overlay=lambda store, account: {}),
    )
    monkeypatch.setattr(factory, 'build_all', lambda tools: [])
    monkeypatch.setattr(factory, 'internal_tools', lambda: {})
    monkeypatch.setattr(factory, 'control', SimpleNamespace(control_tools=lambda: []))
    monkeypatch.setattr(factory, 'build_graph', fake_build_graph)

    def service():
        return factory.service(
            account='default',
            provider_id='',
            model='',
            model_factory=lambda provider, model: 'm',
        )

    try:
        service()
        memory = tmp_path / 'harness' / 'memory.md'
        assert '我偏好中文回答' in memory.read_text(encoding='utf-8')
        assert built[-1] == ['./memory.md']
        store.add_memory('default', '第二件事')
        service()
        assert len(built) == 2, 'a memory change is a different graph'
        assert '第二件事' in memory.read_text(encoding='utf-8')
    finally:
        factory.reset()


def test_a_withdrawn_panel_leaves_the_turn_not_only_the_rail(tmp_path, monkeypatch):
    """Switching a panel off withdraws its tools, skills and paragraph from the assistant.

    The panel contract says a disabled panel is off everywhere; the rail alone is not enough. The
    withdrawn set is also part of the graph key, so the cached graph that still offered the tools
    is not reused.
    """
    from ai_host.harness import factory

    factory.reset()
    monkeypatch.setattr(factory, '_data_dir', lambda account: tmp_path)
    state = {'tools': {'todo_list'}, 'skills': {'knowledge_curator'}, 'paragraphs': ['待办面板已停用']}
    synced = []
    built = []

    monkeypatch.setattr(factory, 'panel_access', SimpleNamespace(withdrawal=lambda account: dict(state)))
    monkeypatch.setattr(factory, '_provider', lambda store, provider_id, account: SimpleNamespace(spec=None))
    monkeypatch.setattr(factory, '_checkpointer', lambda account: None)
    monkeypatch.setattr(
        factory,
        'plugins',
        SimpleNamespace(tool_overlay=lambda store, account: {}, skill_overlay=lambda store, account: {}),
    )
    monkeypatch.setattr(
        factory, 'skill_files', SimpleNamespace(sync=lambda root, declared: synced.append(set(declared)))
    )
    monkeypatch.setattr(factory, 'internal_tools', lambda: {'todo_list': 'todo-spec', 'keep_tool': 'keep-spec'})
    monkeypatch.setattr(factory, 'build_all', sorted)
    monkeypatch.setattr(factory, 'control', SimpleNamespace(control_tools=lambda: []))
    monkeypatch.setattr(factory, 'build_graph', lambda **kwargs: (built.append(kwargs), object())[1])

    def turn():
        factory.service(
            account='default',
            provider_id='',
            model='',
            model_factory=lambda provider, model: 'm',
        )

    try:
        turn()
        assert built[-1]['tools'] == ['keep_tool'], 'the withdrawn tool is not offered'
        assert '待办面板已停用' in built[-1]['system_prompt']
        assert 'knowledge_curator' not in synced[-1], 'the withdrawn skill is not written for the engine'

        state['tools'] = set()
        state['skills'] = set()
        state['paragraphs'] = []
        turn()
        assert len(built) == 2, 'the withdrawn set is part of the graph key, so the graph rebuilds'
        assert built[-1]['tools'] == ['keep_tool', 'todo_list'], 'enabling it again restores the tool'
        assert 'knowledge_curator' in synced[-1]
    finally:
        factory.reset()


def test_a_graph_follows_the_key_it_was_built_with(monkeypatch):
    from ai_host.harness import factory

    factory.reset()
    built = []

    def fake_build_graph(*, model, **_kwargs):
        built.append(model)
        return object()

    monkeypatch.setattr(factory, '_provider', lambda store, provider_id, account: SimpleNamespace(spec=None))
    monkeypatch.setattr(factory, '_checkpointer', lambda account: None)
    monkeypatch.setattr(
        factory,
        'plugins',
        SimpleNamespace(tool_overlay=lambda store, account: {}, skill_overlay=lambda store, account: {}),
    )
    monkeypatch.setattr(factory, 'skill_files', SimpleNamespace(sync=lambda root, declared: None))
    monkeypatch.setattr(factory, 'build_all', lambda tools: [])
    monkeypatch.setattr(factory, 'internal_tools', lambda: {})
    monkeypatch.setattr(factory, 'control', SimpleNamespace(control_tools=lambda: []))
    monkeypatch.setattr(factory, 'build_graph', fake_build_graph)

    def service_with(api_key):
        return factory.service(
            account='default',
            provider_id='openrouter',
            model='free/model',
            api_key=api_key,
            model_factory=lambda provider, model: f'{model}|{api_key}',
        )

    try:
        service_with('k-first')
        service_with('k-first')
        assert built == ['free/model|k-first'], 'the same key reuses its graph'

        service_with('k-second')
        assert built == ['free/model|k-first', 'free/model|k-second'], 'a new key builds its own graph'

        # The client built without a key never stands in for a keyed turn.
        service_with('')
        assert built[-1] == 'free/model|'
    finally:
        factory.reset()
