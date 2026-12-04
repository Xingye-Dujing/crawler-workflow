"""The one catalog question the panel asks: can this model carry the history it is about to receive?

Tools and inline images are block shapes a provider either accepts or does not; the check is about the
stored transcript, not the new answer. The product provider spec already declares those capabilities,
so this is a thin read over ``ai.providers.registry``.
"""

from __future__ import annotations

from ai.providers import registry

from ai_host.harness.errors import HarnessError


class CatalogView:
    def history_problems(self, provider_id: str, model: str, messages) -> list[str]:
        provider = registry.get_provider(provider_id)
        spec = provider.spec
        if model and spec.models and spec.model(model) is None and not spec.models_url:
            raise HarnessError('model.unknown', kind='refused', key='model.unknown', detail=model)
        has_tools = False
        has_images = False
        for message in messages or ():
            for block in message.get('blocks') or ():
                kind = str(block.get('type') or '')
                if kind in ('tool_use', 'tool_result'):
                    has_tools = True
                elif kind == 'image':
                    has_images = True
        problems = []
        if has_tools and not spec.supports('tools', model):
            problems.append('tools')
        if has_images and not (spec.supports('vision', model) and spec.supports('inline_images', model)):
            problems.append('inline_images')
        return problems
