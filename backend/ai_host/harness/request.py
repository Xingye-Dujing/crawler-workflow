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
    #: The composer's 深度思考 switch. Honoured where the provider declares ``thinking``; refused by
    #: name where it does not (a turn that silently answers without it is a lie about the model).
    thinking: bool = False
    #: The composer's 联网搜索 switch. The harness has one web capability — ``web_search`` /
    #: ``fetch_url`` tools — so this steers THIS turn to use them once instead of guessing.
    web_search: bool = False
    #: ``build`` is the only mode: every turn may read and write. Anything else is refused by name.
    agent_mode: str = 'build'
    #: An external agent (``opencode``, ``codebuddy``) runs this turn instead of a provider/model.
    #: ``scope`` is the owner's pre-turn permission choice (``read``/``project``/``full``).
    runtime: str = ''
    scope: str = ''
