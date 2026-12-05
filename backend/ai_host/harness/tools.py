"""ToolSpec -> LangChain tool, with the product's execution context travelling beside the call.

The handler keeps its ``(args, ctx)`` shape. The context lives in a ``ContextVar`` instead of being
closed over, so one compiled graph can serve several accounts: the runner sets it for the duration of
a turn and resets it after, and a tool never has to know which account it is running for.

Schemas are passed through untouched. ``StructuredTool`` accepts the product's JSON Schema dict
directly, so an array, an enum or a nested object keeps its shape for the model instead of being
flattened into strings by a hand-written converter.
"""

from __future__ import annotations

from contextvars import ContextVar

from ai.tools.policy import CONTROL_TOOLS
from langchain_core.tools import StructuredTool

_CTX: ContextVar[dict | None] = ContextVar('harness_tool_context', default=None)


def bind_context(ctx: dict | None):
    """Make ``ctx`` the current turn's context; the returned token restores the previous one."""
    return _CTX.set(dict(ctx or {}))


def reset_context(token) -> None:
    _CTX.reset(token)


def context() -> dict:
    return _CTX.get() or {}


def to_tool(spec) -> StructuredTool | None:
    """One product tool as a LangChain tool, or ``None`` for a control tool (the runner handles it)."""
    if getattr(spec, 'control', False) or spec.name in CONTROL_TOOLS:
        return None

    def run(**kwargs):
        from ai_host.harness.progress import reporter_for

        ctx = context()
        if ctx.get('read_only') and str(getattr(spec, 'permission', '') or '').split(':', 1)[0] in ('write', 'exec'):
            from i18n import t

            return {'ok': False, 'error': t('ai.planReadOnly'), 'refused': 'plan'}
        report = reporter_for(spec.name)
        if report is not None:
            ctx = {**ctx, 'report': report}
        return spec.handler(kwargs, ctx)

    return StructuredTool.from_function(
        func=run,
        name=spec.name,
        description=str(spec.description or ''),
        args_schema=spec.parameters or {'type': 'object', 'properties': {}},
    )


def build_all(registry) -> list:
    """Every executable tool, in declaration order. Skips names that resolve to no handler."""
    tools = []
    for name in sorted(registry):
        spec = registry[name]
        tool = to_tool(spec)
        if tool is not None:
            tools.append(tool)
    return tools
