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


def build(
    provider,
    model: str,
    api_key: str = '',
    *,
    temperature: float = 0.0,
    timeout: int = 120,
    reasoning_effort: str = '',
    num_ctx: int = OLLAMA_CONTEXT,
):
    """One provider spec as a LangChain chat model. Refuses by name when the package is absent."""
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
            client_kwargs={'timeout': int(timeout or 120)},
        )
    try:
        from langchain_openai import ChatOpenAI
    except ImportError as exc:  # pragma: no cover
        raise AIError('ai.providerPackageMissing', kind='error', provider=spec.id) from exc
    base = str(spec.base_url or '').rstrip('/')
    # The product catalog stores the full endpoint for some transports; ChatOpenAI appends the path.
    if base.endswith('/chat/completions'):
        base = base[: -len('/chat/completions')]
    return ChatOpenAI(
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
