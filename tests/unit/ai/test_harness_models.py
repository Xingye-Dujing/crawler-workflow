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


def test_a_gateways_reasoning_delta_is_kept_on_the_chunk():
    """The vendor wrapper drops non-standard response fields; without this the chain of thought
    never left the gateway, so every OpenAI-compatible model looked like it did not think."""
    from ai.providers import registry
    from ai_host.harness.models import build
    from langchain_core.messages import AIMessageChunk

    model = build(registry.get_provider('deepseek'), 'deepseek-flash', 'test-key')
    convert = model._convert_chunk_to_generation_chunk

    plain = {
        'choices': [{'delta': {'role': 'assistant', 'content': '答案', 'reasoning_content': '先想'}}],
        'model': 'deepseek-flash',
    }
    generation = convert(plain, AIMessageChunk, None)
    assert generation.message.additional_kwargs['reasoning_content'] == '先想'

    # OpenRouter ships the chain as a list of parts.
    details = {
        'choices': [
            {'delta': {'role': 'assistant', 'reasoning_details': [{'type': 'reasoning.text', 'text': '第二步'}]}}
        ],
        'model': 'openrouter/model',
    }
    generation = convert(details, AIMessageChunk, None)
    assert generation.message.additional_kwargs['reasoning_content'] == '第二步'


def test_a_local_model_is_asked_to_reason_in_its_own_dialect():
    """ChatOllama takes a ``reasoning`` flag; without it the daemon keeps the chain in ``<think>``
    tags or never returns it, so a local turn had nothing to show."""
    from ai.providers import registry
    from ai_host.harness.models import build

    ollama = registry.get_provider('ollama')
    assert build(ollama, 'qwen3.5:9b', thinking=True).reasoning is True
    assert build(ollama, 'qwen3.5:9b', thinking=False).reasoning is False
    assert build(ollama, 'qwen3.5:9b').reasoning is None, 'a resume carries no switch'
