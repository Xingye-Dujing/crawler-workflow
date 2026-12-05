"""OpenCode Zen: the Console catalogue — pay-per-use credits plus a free tier.

Zen and Go are two products on one gateway. Go (``opencode_go``) is the subscription endpoint, and
its own list is what a Go plan may call. Zen is the Console catalogue at
``/inference/openai/v1/chat/completions``: the same OpenAI-compatible wire, a different key and a
different model list, which is the only place the ``-free`` ids exist.

The catalogue is read live from the public ``/zen/v1/models`` on every page load
(``public_models=True``), so a free model that appears or retires there needs no release. The
gateway's own documentation says the free tier may require the official OpenCode client; when it
refuses, the refusal is the gateway's sentence, never a silent empty answer. Only rows whose native
API is Chat Completions are listed — this transport cannot speak the others.

The models below are the offline FALLBACK: the free Chat Completions set as published when this
was written, so a first run without a network still offers something callable.
"""

from ai.providers.openai_compat import OpenAICompatibleProvider
from ai.types import ModelSpec, ProviderSpec

ZEN_TEXT = frozenset({'thinking', 'tools', 'ask_user'})
ZEN_VISION = ZEN_TEXT | frozenset({'vision', 'inline_images'})

SPEC = ProviderSpec(
    id='opencode_zen',
    label_key='ai.provider.opencode_zen',
    notes_key='ai.providerNote.opencode_zen',
    protocol='openai',
    base_url='https://opencode.ai/inference/openai/v1/chat/completions',
    models=(
        ModelSpec('big-pickle', 'Big Pickle', 200_000, ZEN_TEXT),
        ModelSpec('deepseek-v4.1-flash-free', 'DeepSeek V4.1 Flash Free', 200_000, ZEN_VISION),
        ModelSpec('flint-40b-free', 'Flint 40B Free', 262_144, ZEN_TEXT),
        ModelSpec('hy4-flash-free', 'Hy4 flash Free', 1_048_576, ZEN_VISION),
        ModelSpec('iceman-free', 'Iceman Free', 262_144, ZEN_TEXT),
        ModelSpec('mimo-v2.6-flash-free', 'MiMo-V2.6-Flash Free', 200_000, ZEN_VISION),
        ModelSpec('nemotron-3.5-lightning-free', 'Nemotron 3.5 Lightning Free', 262_144, ZEN_TEXT),
        ModelSpec('nemotron-3.5-super-vl-free', 'Nemotron 3.5 Super VL Free', 1_048_576, ZEN_VISION),
        ModelSpec('seaglass-alpha-free', 'Seaglass Alpha Free', 1_048_576, ZEN_TEXT),
    ),
    capabilities=ZEN_TEXT,
    models_url='https://opencode.ai/zen/v1/models',
    public_models=True,
)


class OpenCodeZenProvider(OpenAICompatibleProvider):
    def __init__(self):
        super().__init__(SPEC, user_agent='CaiXiHui-AI/1.0')

    @staticmethod
    def _accept_model(row: dict) -> bool:
        """Only a model whose native API is Chat Completions can be picked for this transport."""
        api = row.get('api') if isinstance(row.get('api'), dict) else {}
        return 'chat-completions' in api
