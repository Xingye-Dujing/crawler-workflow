"""The product's provider catalog as the chat route sees it: repair a retired model id once, at the door."""

from __future__ import annotations

#: Model ids the framework shipped before the catalog was wired to the product. A chat saved with
#: one of these would be sent to the provider verbatim and refused with 400.
LEGACY_MODELS = {
    'deepseek': {'deepseek-chat': 'deepseek-flash', 'deepseek-reasoner': 'deepseek-flash'},
    'opencode_go': {'opencode-go': 'deepseek-v4.1-flash'},
    'openrouter': {
        'openai/gpt-4o-mini': 'openrouter/free',
        'anthropic/claude-3.5-sonnet': 'openrouter/free',
    },
}


def resolve_model(provider_id: str, model: str) -> str:
    """The stored model, unless it is one of the framework's retired placeholder ids.

    A gateway publishes its catalogue live; a model id that is not in the static fallback is NOT
    automatically wrong (the whole point of the live list). Only an id the framework once shipped
    as a placeholder is rewritten, and only when it is empty or a known alias.
    """
    from ai.providers import registry as product_registry

    provider = product_registry.PROVIDERS.get(str(provider_id or '').strip())
    if provider is None or not provider.spec.models:
        return model
    valid = {item.id for item in provider.spec.models}
    chosen = str(model or '')
    if chosen and chosen not in LEGACY_MODELS.get(provider.spec.id, {}):
        return chosen
    alias = LEGACY_MODELS.get(provider.spec.id, {}).get(chosen, '')
    return alias if alias in valid else (chosen or provider.spec.models[0].id)
