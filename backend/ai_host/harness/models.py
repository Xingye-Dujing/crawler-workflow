"""The product's provider catalog as LangChain chat models.

Transport only: a provider is an endpoint plus a key, never a product fact. DeepSeek, OpenRouter and
the OpenCode Go gateway all speak ``/v1/chat/completions``, so they share ``ChatOpenAI``; Ollama keeps
its own client because its base URL, model tags and context flag are not OpenAI-shaped.

This module imports the vendor packages lazily. A build that never selects a provider must not pay
for importing it, and a missing optional package becomes a named refusal instead of an ImportError at
startup.
"""

from __future__ import annotations

from ai.errors import AIError

#: Ollama's default context. A 45-tool turn needs several thousand tokens before the first message;
#: the daemon's own default (4k on some builds) silently truncates the tool list and the model then
#: answers as if it had fewer tools.
OLLAMA_CONTEXT = 16384


def _reasoning_text(delta: dict) -> str:
    """A reasoning delta from an OpenAI-compatible gateway, in any of the shapes it ships.

    ``reasoning_content`` (DeepSeek, GLM/Kimi gateways), ``reasoning`` (some gateways) and
    ``reasoning_details`` (OpenRouter: a list of parts) all mean the same chain of thought. The
    vendor SDK parses them as extra fields; the transport below rescues them instead of dropping
    them, which is what made every gateway look like it never reasoned.
    """
    for key in ('reasoning_content', 'reasoning'):
        value = delta.get(key)
        if isinstance(value, str) and value:
            return value
    details = delta.get('reasoning_details')
    if isinstance(details, list):
        return ''.join(str(part.get('text') or '') for part in details if isinstance(part, dict) and part.get('text'))
    return ''


def _chat_model_class():
    """``ChatOpenAI`` with the gateway's reasoning delta kept on the chunk.

    The vendor wrapper documents that non-standard response fields are not extracted (it targets
    the official OpenAI API): pointing it at DeepSeek/OpenRouter/Go/Zen silently threw the thinking
    chain away. The SDK's chunk dict still carries those extra keys, so they are attached to the
    LangChain chunk here and the runner reads them.
    """
    from langchain_core.messages import AIMessageChunk
    from langchain_openai import ChatOpenAI

    class ReasoningChatOpenAI(ChatOpenAI):
        def _convert_chunk_to_generation_chunk(self, chunk, default_chunk_class, base_generation_info):
            generation = super()._convert_chunk_to_generation_chunk(chunk, default_chunk_class, base_generation_info)
            if generation is None or not isinstance(generation.message, AIMessageChunk):
                return generation
            choices = chunk.get('choices') or (chunk.get('chunk') or {}).get('choices') or []
            delta = (choices[0].get('delta') if choices else None) or {}
            text = _reasoning_text(delta) if isinstance(delta, dict) else ''
            if text:
                previous = str(generation.message.additional_kwargs.get('reasoning_content') or '')
                generation.message.additional_kwargs['reasoning_content'] = previous + text
            return generation

    return ReasoningChatOpenAI


def build(
    provider,
    model: str,
    api_key: str = '',
    *,
    temperature: float = 0.0,
    timeout: int = 120,
    reasoning_effort: str = '',
    thinking: bool | None = None,
    num_ctx: int = OLLAMA_CONTEXT,
):
    """One provider spec as a LangChain chat model. Refuses by name when the package is absent.

    ``thinking`` is the composer switch as the provider's own dialect: Ollama takes it as its
    ``reasoning`` flag (its transport never sees the request otherwise, and a local model then keeps
    its chain inside ``<think>`` tags or drops it), the OpenAI-compatible class as
    ``reasoning_effort``. ``None`` means "no opinion" (a resume or a retry): the model's default.
    """
    spec = provider.spec
    if spec.id == 'ollama':
        try:
            from langchain_ollama import ChatOllama
        except ImportError as exc:  # pragma: no cover - exercised by packaging, not by a unit test
            raise AIError('ai.providerPackageMissing', kind='error', provider='ollama') from exc
        return ChatOllama(
            model=model,
            base_url=str(spec.base_url or '').rstrip('/'),
            temperature=temperature,
            num_ctx=int(num_ctx or OLLAMA_CONTEXT),
            reasoning=thinking,
            client_kwargs={'timeout': int(timeout or 120)},
        )
    if not reasoning_effort and thinking is True:
        reasoning_effort = 'medium'
    try:
        chat_openai = _chat_model_class()
    except ImportError as exc:  # pragma: no cover
        raise AIError('ai.providerPackageMissing', kind='error', provider=spec.id) from exc
    base = str(spec.base_url or '').rstrip('/')
    # The product catalog stores the full endpoint for some transports; ChatOpenAI appends the path.
    if base.endswith('/chat/completions'):
        base = base[: -len('/chat/completions')]
    return chat_openai(
        model=model,
        base_url=base,
        api_key=api_key or 'not-needed',
        temperature=temperature,
        timeout=int(timeout or 120),
        # A gateway that identifies its clients by a header needs it here too: this client is not the
        # provider's own HTTP transport, and one declaration serves both.
        default_headers=dict(provider.transport_headers()),
        # An explicit field, not a model_kwargs entry: LangChain 1.x warns (and may drop it) when a
        # known parameter travels as an opaque extra body field.
        reasoning_effort=reasoning_effort or None,
    )
