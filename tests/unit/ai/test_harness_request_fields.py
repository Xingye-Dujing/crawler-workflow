"""The composer's switches are server promises: ``thinking`` maps to reasoning effort, or is refused."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip('deepagents')

pytestmark = pytest.mark.unit


def _stub_factory(monkeypatch):
    """Capture the policy and the model factory; never compile a graph or open a store."""
    from ai_host.harness import factory
    from ai_host.harness.policy import HarnessPolicy

    seen: dict = {}

    def fake_graph(account, provider_id, model, model_factory, policy, api_key='', agent_mode='build'):
        seen.update({'account': account, 'provider': provider_id, 'model': model, 'policy': policy})
        return SimpleNamespace()

    monkeypatch.setattr(factory, '_graph', fake_graph)
    monkeypatch.setattr(factory, 'store_for', lambda account: SimpleNamespace())
    monkeypatch.setattr(HarnessPolicy, 'load', staticmethod(lambda: HarnessPolicy(reasoning_effort='')))
    return factory, seen


def test_thinking_asks_for_reasoning_and_off_sends_none(monkeypatch):
    factory, seen = _stub_factory(monkeypatch)

    factory.service(account='', provider_id='deepseek', model='deepseek-flash', thinking=True)
    assert seen['policy'].reasoning_effort == 'medium'
    assert seen['policy'].thinking is True, 'the switch reaches the provider dialect'

    factory.service(account='', provider_id='deepseek', model='deepseek-flash', thinking=False)
    assert seen['policy'].reasoning_effort == '', 'the switch off must not claim a thinking turn'
    assert seen['policy'].thinking is False


def test_the_configured_effort_wins_over_the_fallback(monkeypatch):
    from ai_host.harness import factory as module
    from ai_host.harness.policy import HarnessPolicy

    seen = {}

    def fake_graph(account, provider_id, model, model_factory, policy, api_key='', agent_mode='build'):
        seen['policy'] = policy
        return SimpleNamespace()

    monkeypatch.setattr(module, '_graph', fake_graph)
    monkeypatch.setattr(module, 'store_for', lambda account: SimpleNamespace())
    monkeypatch.setattr(HarnessPolicy, 'load', staticmethod(lambda: HarnessPolicy(reasoning_effort='high')))

    module.service(account='', provider_id='deepseek', model='deepseek-flash', thinking=True)
    assert seen['policy'].reasoning_effort == 'high'


def test_a_model_without_thinking_is_refused_by_name(monkeypatch):
    from ai_host.harness.errors import HarnessError

    factory, seen = _stub_factory(monkeypatch)
    with pytest.raises(HarnessError) as refused:
        factory.service(account='', provider_id='opencode_go', model='hy4', thinking=True)
    assert refused.value.key == 'ai.thinkingUnsupported'
    assert 'policy' not in seen, 'a refused turn never compiles a graph'
