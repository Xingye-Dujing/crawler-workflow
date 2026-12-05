"""The provider catalog's LangChain model: known fields stay explicit, not opaque body extras."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_reasoning_effort_is_declared_not_smuggled_through_model_kwargs():
    from ai.providers import registry
    from ai_host.harness.models import build

    model = build(registry.get_provider('deepseek'), 'deepseek-flash', 'test-key', reasoning_effort='high')
    assert model.reasoning_effort == 'high'
    assert 'reasoning_effort' not in (model.model_kwargs or {})


def test_a_gateways_wire_identity_reaches_the_engine_client():
    """OpenCode Go refuses a request without ``x-opencode-session``; its own HTTP transport sent it,
    but the engine builds ``ChatOpenAI`` itself, so the provider declares the header once and the
    engine hands it to that client (measured: a real free-model turn answered 400 without this)."""
    from ai.providers import registry
    from ai_host.harness.models import build

    provider = registry.get_provider('opencode_go')
    model = build(provider, 'iceman-contributor-free', 'test-key')
    headers = model.default_headers or {}
    assert headers.get('x-opencode-session') == provider._session
    assert headers.get('x-opencode-session')

    # Every other transport keeps an empty answer rather than borrowing Go's identity.
    assert build(registry.get_provider('deepseek'), 'deepseek-flash', 'test-key').default_headers == {}
