"""One turn request, product-owned: the HTTP body mapped once, before any engine sees it."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ChatRequest:
    """What one HTTP chat body contributes to a turn; the engine reads only these fields."""

    text: str
    conversation_id: str = ''
    skills: list = field(default_factory=list)
    provider: str = ''
    model: str = ''
    api_key: str = ''
    context_payload: dict = field(default_factory=dict)
