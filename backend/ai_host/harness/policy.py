"""The product settings a harness turn actually obeys.

Each field here changes something the turn does; a knob with no consumer is not in this object. The
old engine read eleven AI settings; four of them (web-search default, two token budgets, replay
chars) had no consumer left once the engine went, so they were removed from the schema rather than
read here to satisfy a gate.
"""

from __future__ import annotations

from dataclasses import dataclass

from runtime.settings import get_setting


def _setting_number(key: str, default, cast):
    """One persisted number, with ``0`` meaning what the schema says, not "unset".

    ``get_setting(key) or default`` silently replaced a deliberate zero (temperature 0, tool-result
    limit 0 = unlimited) with the default. Only a missing or blank value falls back here.
    """
    value = get_setting(key)
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    return cast(value)


@dataclass(frozen=True)
class HarnessPolicy:
    temperature: float = 0.3
    timeout: int = 120
    safety: str = 'high'
    context_scope: str = 'summary'
    max_context_chars: int = 500000
    max_tool_result_chars: int = 0
    reasoning_effort: str = ''
    #: The composer's 深度思考 switch as this turn asked it: ``True``/``False`` are the user's
    #: choice, ``None`` means "no opinion" (a resume or a retry). A provider's own dialect reads it;
    #: it is not a persisted setting, so ``load()`` leaves it unset.
    thinking: bool | None = None

    @classmethod
    def load(cls) -> HarnessPolicy:
        return cls(
            temperature=_setting_number('ai_temperature', 0.3, float),
            timeout=_setting_number('ai_request_timeout', 120, int),
            safety=str(get_setting('ai_safety_level') or '').strip() or 'high',
            context_scope=str(get_setting('ai_context_scope') or '').strip() or 'summary',
            max_context_chars=_setting_number('ai_max_context_chars', 500000, int),
            max_tool_result_chars=_setting_number('ai_max_tool_result_chars', 0, int),
            reasoning_effort=str(get_setting('ai_reasoning_effort') or '').strip(),
        )

    def system_prompt(self, base: str) -> str:
        """The product prompt plus the facts the chosen scope allows, capped in one place."""
        parts = [str(base or '').strip()]
        parts.append(f'安全级别：{self.safety}。不执行破坏性操作、不越过账号边界。')
        if self.context_scope != 'off':
            from ai.context import project_facts

            facts = project_facts()
            if self.context_scope == 'summary':
                facts = facts[: max(500, self.max_context_chars // 2)]
            parts.append(facts)
        text = '\n\n'.join(part for part in parts if part)
        return text[: max(800, self.max_context_chars)]
