"""OpenRouter's OpenAI-compatible catalog, retained as a free-model fallback.

The row analyzers already used this endpoint. It is now one provider behind the same catalog as
DeepSeek and Go; the existing ``/api/llm/models`` route can keep answering because the catalog
shape is unchanged.

``GET /api/v1/models`` is public, so the picker's static list is the full set of entries whose
prompt and completion prices are both zero (2026-11): every free model, plus OpenRouter's
``openrouter/free`` router. A refresh asks the endpoint again and applies the same predicate —
free models come and go, so the static list is only the starting answer, not a second catalog.
"""

import requests

from ai.providers.openai_compat import OpenAICompatibleProvider
from ai.types import ModelSpec, ProviderSpec

OPENROUTER_CHAT_URL = 'https://openrouter.ai/api/v1/chat/completions'
OPENROUTER_MODELS_URL = 'https://openrouter.ai/api/v1/models'
OPENROUTER_REFERER = 'http://localhost:5000'
OPENROUTER_TITLE = 'Crawler Workflow'

OR_CAPABILITIES = frozenset({'thinking', 'tools', 'ask_user'})
OR_VISION_CAPABILITIES = OR_CAPABILITIES | frozenset({'vision', 'inline_images'})
OR_PLAIN_CAPABILITIES = frozenset({'ask_user'})

SPEC = ProviderSpec(
    id='openrouter',
    label_key='ai.provider.openrouter',
    notes_key='ai.providerNote.openrouter',
    protocol='openai',
    base_url=OPENROUTER_CHAT_URL,
    models=(
        ModelSpec(
            'baidu/ernie-5.5-flash-preview:free', 'Baidu: ERNIE-5.5-Flash-Preview (free)', 1_024_000, OR_CAPABILITIES
        ),
        ModelSpec('liquid/lfm-3-1.7b:free', 'LiquidAI: LFM3-1.7B (free)', 262_144, OR_CAPABILITIES),
        ModelSpec('particle-ai/particle-1:free', 'Particle AI: Particle-1 (free)', 1_048_576, OR_VISION_CAPABILITIES),
        ModelSpec('recursive/flint-v1.0:free', 'Recursive: Flint (free)', 262_144, OR_CAPABILITIES),
        ModelSpec(
            'nvidia/nemotron-3.5-super-vl:free',
            'NVIDIA: Nemotron 3.5 Super VL (free)',
            1_000_000,
            OR_VISION_CAPABILITIES,
        ),
        ModelSpec(
            'nvidia/nemotron-3.5-lightning:free', 'NVIDIA: Nemotron 3.5 Lightning (free)', 1_000_000, OR_CAPABILITIES
        ),
        ModelSpec(
            'nvidia/nemotron-3-ultra-550b-a55b:free', 'NVIDIA: Nemotron 3 Ultra (free)', 1_000_000, OR_CAPABILITIES
        ),
        ModelSpec(
            'nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free',
            'NVIDIA: Nemotron 3 Nano Omni (free)',
            256_000,
            OR_VISION_CAPABILITIES,
        ),
        ModelSpec('google/gemma-4-26b-a4b-it:free', 'Google: Gemma 4 26B A4B (free)', 262_144, OR_VISION_CAPABILITIES),
        ModelSpec('google/gemma-4-31b-it:free', 'Google: Gemma 4 31B (free)', 262_144, OR_VISION_CAPABILITIES),
        ModelSpec('google/lyria-3-pro-preview', 'Google: Lyria 3 Pro Preview', 1_048_576, OR_PLAIN_CAPABILITIES),
        ModelSpec('google/lyria-3-clip-preview', 'Google: Lyria 3 Clip Preview', 1_048_576, OR_PLAIN_CAPABILITIES),
        ModelSpec('openrouter/free', 'Free Models Router', 200_000, OR_VISION_CAPABILITIES),
    ),
    capabilities=OR_CAPABILITIES,
    models_url=OPENROUTER_MODELS_URL,
)


def _is_free(row: dict) -> bool:
    """A model is free when both the prompt and the completion price are exactly zero."""
    pricing = row.get('pricing') or {}
    return str(pricing.get('prompt', '1')) == '0' and str(pricing.get('completion', '1')) == '0'


class OpenRouterProvider(OpenAICompatibleProvider):
    def __init__(self):
        super().__init__(
            SPEC,
            extra_headers={'HTTP-Referer': OPENROUTER_REFERER, 'X-Title': OPENROUTER_TITLE},
            user_agent='CaiXiHui-AI/1.0',
        )

    @staticmethod
    def _accept_model(row: dict) -> bool:
        return _is_free(row)

    def list_models(self, api_key: str = '', host: str = '', timeout: float = 0) -> list:
        try:
            response = requests.get(OPENROUTER_MODELS_URL, timeout=timeout or 15)
            response.raise_for_status()
            rows = response.json().get('data', [])
        except (requests.RequestException, ValueError):
            return super().list_models(api_key, host)
        models = [
            {'id': str(row['id']), 'label': str(row.get('name') or row['id'])}
            for row in rows
            if row.get('id') and _is_free(row)
        ]
        return sorted(models, key=lambda item: item['id']) or super().list_models(api_key, host)


def list_free_models(timeout: int = 15) -> list:
    """The historical helper the AI settings panel calls; one catalog, no second list."""
    response = requests.get(OPENROUTER_MODELS_URL, timeout=timeout)
    response.raise_for_status()
    models = response.json().get('data', [])
    return sorted(model['id'] for model in models if model.get('id') and _is_free(model))
