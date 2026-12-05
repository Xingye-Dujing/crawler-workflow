"""OpenCode Go: the subscription gateway's OpenAI-compatible Chat Completions endpoint.

Go is a curated subscription (Go / Go Plus / Go Teams) for coding-agent traffic. It asks clients to
identify themselves with their own user agent and to carry a stable session id in
``x-opencode-session``; ``OpenAICompatibleProvider._headers`` already sends both. The gateway does
not offer DeepSeek's server tools (search, read-link, files, title, safety), so the capability
manifest leaves them out and a skill that needs one is refused by name.

The catalogue below is a FALLBACK for a gateway that cannot be reached. The authoritative list is
the gateway's own ``/inference/go/v1/models``: ``Provider.list_models`` reads it live, filters to
models whose native API is Chat Completions, and the picker follows. That endpoint answers without a
credential (``public_models=True``), so ``bootstrap`` reads it on every page load and adopts what it
returns — free models appear and retire on the gateway far faster than a release can follow.

``/inference/go/v1/usage`` publishes the rolling (5 h), weekly and monthly meters for the account's
key; :meth:`OpenCodeGoProvider.usage` reads it for the panel's Go-usage block.
"""

import uuid

from ai.providers.openai_compat import OpenAICompatibleProvider
from ai.types import ModelSpec, ProviderSpec

GO_TEXT_CAPABILITIES = frozenset({'thinking', 'tools', 'ask_user'})
GO_VISION_CAPABILITIES = GO_TEXT_CAPABILITIES | frozenset({'vision', 'inline_images'})
GO_TOOLS_ONLY = frozenset({'tools', 'ask_user'})

SPEC = ProviderSpec(
    id='opencode_go',
    label_key='ai.provider.opencode_go',
    notes_key='ai.providerNote.opencode_go',
    protocol='openai',
    base_url='https://opencode.ai/inference/go/openai/v1/chat/completions',
    models=(
        ModelSpec('deepseek-v4.1-flash', 'DeepSeek V4.1 Flash 1017', 1_000_000, GO_TEXT_CAPABILITIES),
        ModelSpec('deepseek-v4-pro', 'DeepSeek V4 Pro', 1_000_000, GO_TEXT_CAPABILITIES),
        ModelSpec('glm-5.3', 'GLM-5.3', 1_000_000, GO_TEXT_CAPABILITIES),
        ModelSpec('glm-5.3-flash', 'GLM-5.3-Flash', 1_000_000, GO_VISION_CAPABILITIES),
        ModelSpec('glm-5.4', 'GLM-5.4', 1_000_000, GO_VISION_CAPABILITIES),
        ModelSpec('hy3', 'Hy3', 256_000, GO_TEXT_CAPABILITIES),
        ModelSpec('hy4-preview', 'Hy4 preview', 1_048_576, GO_TOOLS_ONLY),
        ModelSpec('hy4', 'Hy4', 1_048_576, GO_TOOLS_ONLY),
        ModelSpec('hy4-flash', 'Hy4 flash', 1_048_576, GO_VISION_CAPABILITIES),
        ModelSpec('iceman-contributor-free', 'Iceman Contributor Free', 262_144, GO_TOOLS_ONLY),
        ModelSpec('kimi-k3', 'Kimi K3', 1_048_576, GO_TEXT_CAPABILITIES),
        ModelSpec('kimi-k3.1-pro', 'Kimi K3.1 Pro', 1_048_576, GO_TEXT_CAPABILITIES),
        ModelSpec('mimo-v2.6-flash', 'MiMo-V2.6-Flash', 1_048_576, GO_TEXT_CAPABILITIES),
        ModelSpec('mimo-v2.6-pro', 'MiMo-V2.6-Pro', 1_048_576, GO_TEXT_CAPABILITIES),
        ModelSpec('minimax-m3.1-flash', 'MiniMax M3.1 Flash', 1_000_000, GO_TEXT_CAPABILITIES),
        ModelSpec('minimax-m4', 'MiniMax M4', 1_000_000, GO_VISION_CAPABILITIES),
        ModelSpec('step-5', 'Step 5', 1_000_000, GO_TEXT_CAPABILITIES),
        ModelSpec('beam-contributor', 'Beam Contributor', 1_048_576, GO_VISION_CAPABILITIES),
        ModelSpec('longcat-2.5', 'LongCat-2.5', 1_000_000, GO_VISION_CAPABILITIES),
    ),
    capabilities=GO_TEXT_CAPABILITIES,
    models_url='https://opencode.ai/inference/go/v1/models',
    usage_url='https://opencode.ai/inference/go/v1/usage',
    # The list endpoint is public, so freshness does not have to wait for the user's key.
    public_models=True,
)


class OpenCodeGoProvider(OpenAICompatibleProvider):
    def __init__(self):
        super().__init__(SPEC, user_agent='CaiXiHui-AI/1.0')
        #: A row analyzer has no conversation to name; Go still requires a stable session id. One
        #: per process keeps that traffic routable instead of failing the first row with a 400.
        self._session = uuid.uuid4().hex

    def _headers(self, request: dict) -> dict:
        headers = super()._headers(request)
        headers.setdefault('x-opencode-session', str(request.get('session_id') or '') or self._session)
        return headers

    def transport_headers(self) -> dict:
        """The wire identity for clients that are not this provider's own HTTP transport.

        The engine builds a LangChain ``ChatOpenAI`` directly; without the session id the gateway
        answers 400 "missing x-opencode-session and cannot be routed" before the model is reached.
        """
        return {'x-opencode-session': self._session, 'User-Agent': 'CaiXiHui-AI/1.0'}

    @staticmethod
    def _accept_model(row: dict) -> bool:
        """Only a model whose native API is Chat Completions can be picked for this transport."""
        api = row.get('api') if isinstance(row.get('api'), dict) else {}
        return 'chat-completions' in api

    @staticmethod
    def _model_entry(row: dict) -> dict:
        """The gateway's own facts about a model, in the product's capability vocabulary.

        ``/models`` says what each row can do (tools, reasoning effort, image input, context); the
        picker and the gate read the same row, so a model the gateway adds is usable without a
        release that re-describes it here.
        """
        capabilities: set[str] = set()
        stated = row.get('capabilities') if isinstance(row.get('capabilities'), dict) else {}
        if (stated.get('tools') or {}).get('supported'):
            capabilities |= {'tools', 'ask_user'}
        if (stated.get('reasoning') or {}).get('supported'):
            capabilities.add('thinking')
        modalities = row.get('modalities') if isinstance(row.get('modalities'), dict) else {}
        if any(str(item).startswith('image') for item in modalities.get('input') or ()):
            capabilities |= {'vision', 'inline_images'}
        limit = row.get('limit') if isinstance(row.get('limit'), dict) else {}
        entry = {'id': str(row['id']), 'label': str(row.get('name') or row['id'])}
        try:
            context = int(limit.get('context') or 0)
        except (TypeError, ValueError):
            context = 0
        if context > 0:
            entry['max_context'] = context
        entry['capabilities'] = sorted(capabilities)
        return entry
