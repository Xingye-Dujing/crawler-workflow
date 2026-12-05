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
