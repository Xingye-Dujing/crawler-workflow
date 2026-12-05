"""The helpers every tool shares: one bounded number, and one audit line per management act.

A tool's schema says ``integer``, but a model can still send ``"5 rows"``. Raising ValueError escaped
the tool event (only ``AIError`` is caught) and left a ``tool_use`` with no result, which made every
later turn fail the provider's tool-pair validation. So a number is bounded here, once, for every
domain. The audit line is here for the same reason: two domains (workflows, exports) write one, and
a second copy is how the two formats would drift.
"""

import re


def audit_tool(action: str, name: str, ctx: dict | None = None) -> None:
    """One durable line per management act.

    The transcript and ``agent_steps`` already carry the call; this log line is what an operator
    reads after the fact, and it names the account because the same checkout can serve several.
    """
    import logging

    from runtime import account_context

    from i18n import t

    logging.getLogger('ai.tools').info(
        t(
            'ai.auditLog',
            action=action,
            name=name,
            account=account_context.scope_key(),
            conversation=str((ctx or {}).get('conversation_id') or ''),
        )
    )


def _int_arg(value, default: int = 0, minimum: int | None = None, maximum: int | None = None) -> int:
    """A model-supplied number as a bounded int; a malformed value takes the default."""
    try:
        number = int(float(value))
    except (TypeError, ValueError, OverflowError):
        # A number with a word after it ("5 rows", "10 行") is what a model actually writes; its
        # leading integer is the value it meant, and refusing it would spend a round for nothing.
        match = re.match(r'\s*([+-]?\d+)', str(value or ''))
        number = int(match.group(1)) if match else int(default)
    if minimum is not None:
        number = max(minimum, number)
    if maximum is not None:
        number = min(maximum, number)
    return number
