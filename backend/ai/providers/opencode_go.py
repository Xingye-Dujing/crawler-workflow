"""OpenCode Go: the subscription gateway's OpenAI-compatible Chat Completions endpoint.

Go is a curated subscription (Go / Go Plus / Go Teams) for coding-agent traffic. It asks clients to
identify themselves with their own user agent and to carry a stable session id in
``x-opencode-session``; ``OpenAICompatibleProvider._headers`` already sends both. The gateway does
not offer DeepSeek's server tools (search, read-link, files, title, safety), so the capability
manifest leaves them out and a skill that needs one is refused by name.

The catalogue below is the Go endpoint's own list at ``/inference/go/openai/v1/models`` (2026-11),
filtered to models whose native API is Chat Completions. The gateway also lists Responses-only and
Messages-only models; offering those here would be a picker choice this transport could not run.
A refresh asks the gateway again and applies the same filter.
"""

from ai.providers.openai_compat import OpenAICompatibleProvider
from ai.types import ModelSpec, ProviderSpec

GO_TEXT_CAPABILITIES = frozenset({'thinking', 'tools', 'ask_user'})
GO_VISION_CAPABILITIES = GO_TEXT_CAPABILITIES | frozenset({'vision', 'inline_images'})

SPEC = ProviderSpec(
    id='opencode_go',
    label_key='ai.provider.opencode_go',
    notes_key='ai.providerNote.opencode_go',
    protocol='openai',
    base_url='https://opencode.ai/inference/go/openai/v1/chat/completions',
    models=(
        ModelSpec('deepseek-v4.1-flash', 'DeepSeek V4.1 Flash 1017', 1_000_000, GO_VISION_CAPABILITIES),
        ModelSpec('deepseek-v4-pro', 'DeepSeek V4 Pro', 1_000_000, GO_TEXT_CAPABILITIES),
        ModelSpec('glm-5.3', 'GLM-5.3', 1_000_000, GO_TEXT_CAPABILITIES),
        ModelSpec('glm-5.3-flash', 'GLM-5.3-Flash', 1_000_000, GO_VISION_CAPABILITIES),
        ModelSpec('hy3', 'Hy3', 256_000, GO_TEXT_CAPABILITIES),
        ModelSpec('hy4-preview', 'Hy4 preview', 1_048_576, GO_TEXT_CAPABILITIES),
        ModelSpec('hy4', 'Hy4', 1_048_576, GO_VISION_CAPABILITIES),
        ModelSpec('hy4-flash-free', 'Hy4 flash Free', 1_048_576, GO_VISION_CAPABILITIES),
        ModelSpec('kimi-k2.7-code', 'Kimi K2.7 Code', 262_144, GO_VISION_CAPABILITIES),
        ModelSpec('kimi-k3', 'Kimi K3', 1_048_576, GO_VISION_CAPABILITIES),
        ModelSpec('kimi-k3.1-pro', 'Kimi K3.1 Pro', 1_048_576, GO_VISION_CAPABILITIES),
        ModelSpec('mimo-v2.6-flash', 'MiMo-V2.6-Flash', 1_048_576, GO_VISION_CAPABILITIES),
        ModelSpec('mimo-v2.6-pro', 'MiMo-V2.6-Pro', 1_048_576, GO_VISION_CAPABILITIES),
        ModelSpec('minimax-m3.1-flash', 'MiniMax M3.1 Flash', 1_000_000, GO_VISION_CAPABILITIES),
        ModelSpec('step-5-preview', 'Step 5 Preview', 1_000_000, GO_VISION_CAPABILITIES),
        ModelSpec('beam-free', 'Beam Free', 1_048_576, GO_TEXT_CAPABILITIES),
        ModelSpec('hungerg-free', 'HungerG Free', 1_000_000, GO_VISION_CAPABILITIES),
        ModelSpec('longcat-2.5', 'LongCat-2.5', 1_000_000, GO_VISION_CAPABILITIES),
    ),
    capabilities=GO_TEXT_CAPABILITIES,
    models_url='https://opencode.ai/inference/go/v1/models',
)


class OpenCodeGoProvider(OpenAICompatibleProvider):
    def __init__(self):
        super().__init__(SPEC, user_agent='CaiXiHui-AI/1.0')

    @staticmethod
    def _accept_model(row: dict) -> bool:
        """Only a model whose native API is Chat Completions can be picked for this transport."""
        api = row.get('api') if isinstance(row.get('api'), dict) else {}
        return 'chat-completions' in api
