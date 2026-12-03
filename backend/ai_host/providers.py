"""The product's provider catalog as the workspace sees it.

The framework ships generic placeholder models; the product owns the real list. These two
functions are the seam: one corrects the workspace's picker, the other repairs a model id a chat
saved before that correction existed.
"""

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


def sync_workspace_catalog(workspace) -> None:
    """Put the product's provider facts into the workspace's picker, keeping framework transports.

    The framework ships generic placeholder models (`deepseek-chat`, `opencode-go` on a loopback
    port, two paid OpenRouter ids); the workspace API reads THAT catalog, so correcting the product
    catalog alone left the UI unchanged. A host owns its provider facts, so this replaces only the
    declarations of an entry the workspace already has — never its transport, credentials or scope.
    """
    from agent_workspace.types import ModelSpec as WorkspaceModelSpec
    from agent_workspace.types import ProviderSpec as WorkspaceProviderSpec
    from ai.providers import registry as product_registry

    for provider_id, provider in product_registry.PROVIDERS.items():
        if provider_id == 'ollama':
            # A local daemon's tags are read live by the framework transport; a static product list
            # here would pin a model the user may not have pulled.
            continue
        entry = workspace.catalog.get(provider_id, check_scope=False)
        if entry is None:
            continue
        current = entry.spec
        models = []
        for model in provider.spec.models:
            declared = current.model(model.id)
            models.append(
                WorkspaceModelSpec(
                    model.id,
                    model.label,
                    model.max_context,
                    declared.capabilities if declared else current.capabilities,
                )
            )
        if not models:
            continue
        # The framework's DeepSeek transport uses the full endpoint, while the OpenAI-compatible
        # transports append `/chat/completions` themselves. Match the shape each one already has.
        base = str(provider.spec.base_url or current.base_url)
        if not str(current.base_url).rstrip('/').endswith('/chat/completions'):
            base = base.removesuffix('/chat/completions')
        entry.spec = WorkspaceProviderSpec(
            id=current.id,
            label_key=provider.spec.label_key,
            notes_key=provider.spec.notes_key,
            protocol=current.protocol,
            base_url=base,
            models=tuple(models),
            requires_key=current.requires_key,
            local_only=current.local_only,
            max_parallel=current.max_parallel,
            capabilities=current.capabilities,
            models_url=provider.spec.models_url or current.models_url,
        )
