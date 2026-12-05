"""A provider declared by a plugin: an OpenAI-compatible endpoint plus its model list.

The product's catalog is a slice of code (``ai/providers/registry.py``); a provider pack is data a
user installs, so it cannot ship a class. Everything the chat door and the picker read lives on the
``ProviderSpec``, and the transport is the same ``OpenAICompatibleProvider`` OpenRouter and the
OpenCode Go gateway already use — one wire implementation, two ways to declare an endpoint.

A pack is per-account: the ledger row lives in that account's ``ai.db``, and resolution asks the
ledger before the product catalog, so one account's endpoint is never offered to another.
"""

from __future__ import annotations

from ai.providers.openai_compat import OpenAICompatibleProvider
from ai.types import ModelSpec, ProviderSpec


def build(entry: dict) -> OpenAICompatibleProvider:
    """One validated manifest entry as a provider the chat door can build a model from."""
    models = tuple(
        ModelSpec(
            id=str(model.get('id') or ''),
            label=str(model.get('label') or model.get('id') or ''),
            max_context=int(model.get('max_context') or 128000),
            capabilities=frozenset(str(item) for item in model.get('capabilities') or ()),
        )
        for model in entry.get('models') or ()
    )
    spec = ProviderSpec(
        id=str(entry.get('id') or ''),
        label_key='',
        notes_key='',
        protocol='openai',
        base_url=str(entry.get('base_url') or ''),
        models=models,
        requires_key=bool(entry.get('requires_key', True)),
        capabilities=frozenset(str(item) for item in entry.get('capabilities') or ()),
        label=str(entry.get('name') or entry.get('id') or ''),
        notes=str(entry.get('description') or ''),
    )
    return OpenAICompatibleProvider(spec, user_agent='CaiXiHui-AI/1.0')
